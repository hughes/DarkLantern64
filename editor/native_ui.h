#pragma once

#include <BUI_kit.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace dl64
{
// Retained widgets bind to the canonical document. Input captures values now;
// document mutations run in the project's existing deferred command boundary.
class NativeUi
{
  public:
    using Action = std::function<void()>;
    using Options = std::vector<std::pair<std::string, std::string>>;
    using Vector = std::array<double, 3>;
    using Rgba = std::array<float, 4>;
    struct MenuItem
    {
        std::string label, shortcut;
        Action action;
        bool enabled = true;
        int checked = -1;
        std::vector<MenuItem> children;
    };

    // Only view preferences survive a rebuild. The new tree supplies all
    // document values and can change section defaults (e.g. a selected region).
    class AreaView
    {
        using Path = std::vector<std::pair<std::string, size_t>>;
        std::map<Path, bool> collapsed_;
        double scroll_ = 0;

        // Ignore intervening rows and columns. Disambiguate repeated captions
        // within each parent section without depending on unrelated siblings.
        template <class Visit> static void Sections(BKNode* root, const Visit& visit)
        {
            Path path;
            std::map<Path, size_t> occurrences;
            const auto walk = [&](const auto& self, BKNode* node) -> void
            {
                const bool panel = std::string_view(BK_node_type(node)) == "panel";
                if (panel)
                {
                    path.emplace_back(BK_get_str(node, "text"), 0);
                    path.back().second = occurrences[path]++;
                    visit(path, node);
                }
                for (int i = 0; i < BK_node_child_count(node); ++i)
                    self(self, BK_node_child(node, i));
                if (panel)
                    path.pop_back();
            };
            walk(walk, root);
        }

      public:
        void Capture(BKNode* scroll)
        {
            scroll_ = BK_get_num(scroll, "scroll");
            collapsed_.clear();
            Sections(scroll, [this](const Path& path, BKNode* panel)
                     {
                         const bool collapsed = BK_get_num(panel, "collapsed") != 0;
                         const bool initiallyOpen = BK_get_num(panel, "default") != 0;
                         if (collapsed == initiallyOpen)
                             collapsed_.emplace(path, collapsed);
                     });
        }
        void Restore(BKNode* scroll) const
        {
            if (!collapsed_.empty())
                Sections(scroll, [this](const Path& path, BKNode* panel)
                         {
                             if (const auto found = collapsed_.find(path); found != collapsed_.end())
                                 BK_set_num(panel, "collapsed", found->second);
                         });
            // BUI clamps the offset to the new content height during layout.
            BK_set_num(scroll, "scroll", scroll_);
        }
    };

    void Attach(BKContext* context, std::function<void(Action)> defer, std::function<bool()> interacting = {},
                std::function<void(Action)> continuousRunner = {})
    {
        context_ = context;
        defer_ = std::move(defer);
        interacting_ = std::move(interacting);
        continuousRunner_ = std::move(continuousRunner);
    }
    void Clear()
    {
        handlers_.clear();
        sync_.clear();
        visibilitySync_.clear();
        menuActions_.clear();
        enabled_.clear();
        defer_ = {};
        interacting_ = {};
        continuousRunner_ = {};
        context_ = nullptr;
    }
    // Call while the old nodes still exist, before replacing or closing an
    // area. Captured document actions already in the host queue remain valid.
    void ForgetSubtree(BKNode* root)
    {
        if (!root)
            return;
        const auto owned = [root](BKNode* node)
        {
            for (auto* ancestor = node; ancestor; ancestor = BK_node_parent(ancestor))
                if (ancestor == root)
                    return true;
            return false;
        };
        if (context_)
        {
            for (int index = 0; index < BK_popup_count(context_); ++index)
                if (owned(BK_popup_owner(context_, index)))
                {
                    BK_close_popups(context_);
                    break;
                }
            if (owned(BK_focus(context_)))
            {
                const bool wasSyncing = syncing_;
                syncing_ = true;
                BK_focus_node(context_, nullptr);
                syncing_ = wasSyncing;
            }
        }
        // Menu specs retain callback pointers until replaced or freed. Clear
        // them before releasing their backing actions, including on nodes the
        // host keeps around as an empty area shell.
        for (const auto& action : menuActions_)
            if (owned(action->node))
                BK_menubutton_set_items(action->node, nullptr, 0);
        std::erase_if(menuActions_, [&](const auto& action) { return owned(action->node); });
        std::erase_if(handlers_, [&](const auto& entry) { return owned(entry.first); });
        std::erase_if(enabled_, [&](const auto& entry) { return owned(entry.first); });
        std::erase_if(visibilitySync_, [&](const auto& entry) { return owned(entry.first); });
        std::erase_if(sync_, [&](const auto& binding) { return owned(binding.node); });
    }
    bool Event(BKNode* node, int kind)
    {
        if (syncing_)
            return false;
        auto found = handlers_.find(node);
        if (found == handlers_.end() || !EventEnabled(node))
            return false;
        found->second(kind);
        return true;
    }
    void Sync()
    {
        struct Guard
        {
            bool& value;
            ~Guard()
            {
                value = false;
            }
        } guard{syncing_};
        syncing_ = true;
        // BUI's enabled flag applies to one node, not its descendants. Compute
        // each local constraint first so nested constraints compose regardless
        // of widget construction or hash-map iteration order.
        for (auto& [node, binding] : enabled_)
        {
            binding.local = binding.initial;
            for (const auto& predicate : binding.predicates)
                binding.local = predicate() && binding.local;
        }
        for (const auto& [node, binding] : enabled_)
            SetNumber(node, "enabled", EffectiveEnabled(node));
        // Visibility controls must run even while hidden, so a model change
        // can reveal a filtered row or pending message on this same pass.
        for (auto& [node, update] : visibilitySync_)
            update();
        for (auto& update : sync_)
            if (SyncVisible(update.node))
                update.action();
    }
    BKContext* Context() const
    {
        return context_;
    }
    // Rows normally share their width between children. Menu/header controls
    // instead occupy their measured text width and the kit's native padding.
    static BKNode* ContentSized(BKNode* node)
    {
        if (node)
            BK_set_num(node, "weight", 0);
        return node;
    }
    BKNode* Node(BKNode* parent, const char* type, const std::string& label = {})
    {
        if (!parent)
            return nullptr;
        auto* node = BK_node_new(type);
        if (!node)
            throw std::bad_alloc();
        if (!label.empty())
            BK_set_str(node, "text", label.c_str());
        BK_node_add(parent, node, -1);
        RegisterEnabled(node);
        return node;
    }
    BKNode* Column(BKNode* parent)
    {
        return Node(parent, "column");
    }
    BKNode* Row(BKNode* parent)
    {
        return Node(parent, "row");
    }
    BKNode* Section(BKNode* parent, const std::string& label, bool open = true)
    {
        auto* panel = Node(parent, "panel", label);
        if (!panel)
            return nullptr;
        BK_set_num(panel, "default", open);
        BK_set_num(panel, "collapsed", !open);
        return BK_node_child(panel, 0);
    }
    BKNode* Label(BKNode* parent, const std::string& text)
    {
        auto* node = Node(parent, "label", text);
        if (node)
            BK_set_num(node, "wrap", 1);
        return node;
    }
    BKNode* Text(BKNode* parent, std::function<std::string()> get)
    {
        auto* node = Label(parent, "");
        Track(node, [node, get = std::move(get)] { SetText(node, "text", get()); });
        return node;
    }
    void Enabled(BKNode* node, std::function<bool()> get)
    {
        if (node && get)
        {
            auto& binding = RegisterEnabled(node);
            binding.initial = true; // an explicit binding owns this flag
            binding.predicates.push_back(std::move(get));
        }
    }
    void Visible(BKNode* node, std::function<bool()> get)
    {
        if (node)
            visibilitySync_[node] = [node, get = std::move(get)] { SetNumber(node, "visible", get()); };
    }
    BKNode* Button(BKNode* parent, const std::string& label, Action action, std::function<bool()> enabled = {})
    {
        auto* node = Node(parent, "button", label);
        if (!node)
            return nullptr;
        handlers_[node] = [this, action = std::move(action)](int kind)
        {
            if (kind == BK_EV_CLICK)
                Queue(action);
        };
        if (enabled)
            Enabled(node, std::move(enabled));
        return node;
    }
    BKNode* Toggle(BKNode* parent, const std::string& label, std::function<bool()> get, std::function<void(bool)> set)
    {
        auto* node = Node(parent, "checkbox");
        if (!node)
            return nullptr;
        BK_set_str(node, "label", label.c_str());
        BK_set_num(node, "weight", 0);
        Track(node, [node, get = std::move(get)] { SetNumber(node, "value", get()); });
        handlers_[node] = [this, node, set = std::move(set)](int kind)
        {
            if (kind == BK_EV_CHANGE)
            {
                const bool value = BK_get_num(node, "value") != 0;
                Queue([set, value] { set(value); });
            }
        };
        return node;
    }
    BKNode* Entry(BKNode* parent, const std::string& label, std::function<std::string()> get,
                  std::function<void(const std::string&)> set, size_t maximum = 512)
    {
        auto* node = Node(parent, "text");
        if (!node)
            return nullptr;
        BK_set_str(node, "label", label.c_str());
        Track(node,
              [this, node, get = std::move(get)]
              {
                  if (!Editing(node))
                      SetText(node, "value", get());
              });
        handlers_[node] = [this, node, set = std::move(set), maximum](int kind)
        {
            if (kind == BK_EV_CHANGE)
            {
                const std::string value = std::string(BK_get_str(node, "value")).substr(0, maximum);
                QueueValue([set, value] { set(value); });
            }
        };
        return node;
    }
    BKNode* Number(BKNode* parent, const std::string& label, std::function<double()> get,
                   std::function<void(double)> set, double minimum = -1e9, double maximum = 1e9, double step = .1,
                   int precision = 3)
    {
        auto* node = Node(parent, "number");
        if (!node)
            return nullptr;
        BK_set_str(node, "label", label.c_str());
        BK_set_num(node, "min", minimum);
        BK_set_num(node, "max", maximum);
        BK_set_num(node, "step", step);
        BK_set_num(node, "precision", precision);
        Track(node,
              [this, node, get = std::move(get)]
              {
                  if (!Editing(node))
                      SetNumber(node, "value", get());
              });
        handlers_[node] = [this, node, set = std::move(set)](int kind)
        {
            if (kind == BK_EV_CHANGE)
            {
                const double value = BK_get_num(node, "value");
                if (std::isfinite(value))
                    QueueValue([set, value] { set(value); });
            }
        };
        return node;
    }
    BKNode* Choice(BKNode* parent, const std::string& label, Options options, std::function<std::string()> get,
                   std::function<void(const std::string&)> set)
    {
        auto* row = Row(parent);
        if (!row)
            return nullptr;
        if (!label.empty())
            Label(row, label);
        Dropdown(row, std::move(options), std::move(get), std::move(set));
        return row;
    }
    // An unlabeled, single-choice control directly in an area header. Keep
    // canonical option keys separate from labels and capture them before the
    // deferred setter can replace this widget's area.
    BKNode* Dropdown(BKNode* parent, Options options, std::function<std::string()> get,
                     std::function<void(const std::string&)> set)
    {
        auto* node = Node(parent, "dropdown");
        if (!node)
            return nullptr;
        // An unmatched canonical ID is unselected, rather than displaying the
        // first option as though it had been assigned. BUI defaults min to 0.
        BK_set_num(node, "min", -1);
        std::vector<const char*> labels;
        for (const auto& option : options)
            labels.push_back(option.second.c_str());
        BK_set_strs(node, "items", labels.data(), static_cast<int>(labels.size()));
        auto values = std::make_shared<Options>(std::move(options));
        Track(node,
              [node, values, get = std::move(get)]
              {
                  const auto value = get();
                  const auto found = std::find_if(values->begin(), values->end(),
                                                  [&](const auto& item) { return item.first == value; });
                  SetNumber(node, "value", found == values->end() ? -1 : found - values->begin());
              });
        handlers_[node] = [this, node, values, set = std::move(set)](int kind)
        {
            const int index = static_cast<int>(BK_get_num(node, "value"));
            if (kind == BK_EV_CHANGE && index >= 0 && index < static_cast<int>(values->size()))
            {
                const std::string value = (*values)[index].first;
                Queue([set, value] { set(value); });
            }
        };
        return node;
    }
    BKNode* Vec3(BKNode* parent, const std::string& label, std::function<Vector()> get,
                 std::function<void(const Vector&)> set, double step = .1)
    {
        auto* body = Section(parent, label);
        for (int axis = 0; axis < 3; ++axis)
            Number(
                body, std::array{"X", "Y", "Z"}[axis], [get, axis] { return get()[axis]; },
                [get, set, axis](double value)
                {
                    auto vector = get();
                    vector[axis] = value;
                    set(vector);
                },
                -1e9, 1e9, step);
        return body;
    }
    BKNode* Color(BKNode* parent, const std::string& label, std::function<Rgba()> get,
                  std::function<void(const Rgba&)> set)
    {
        auto* body = Section(parent, label);
        for (int axis = 0; axis < 4; ++axis)
            Number(
                body, std::array{"Red", "Green", "Blue", "Alpha"}[axis], [get, axis] { return get()[axis]; },
                [get, set, axis](double value)
                {
                    auto color = get();
                    color[axis] = static_cast<float>(value);
                    set(color);
                },
                0, 1, .01);
        return body;
    }
    BKNode* Menu(BKNode* parent, const std::string& label, const std::vector<MenuItem>& items)
    {
        auto* node = ContentSized(Node(parent, "menubutton", label));
        if (!node)
            return nullptr;
        std::vector<std::vector<BKMenuSpec>> storage;
        std::function<std::vector<BKMenuSpec>(const std::vector<MenuItem>&)> build;
        build = [&](const std::vector<MenuItem>& entries)
        {
            std::vector<BKMenuSpec> specs;
            for (const auto& entry : entries)
            {
                BKMenuSpec spec{};
                spec.text = entry.label.c_str();
                spec.shortcut = entry.shortcut.c_str();
                spec.checked = entry.checked;
                spec.enabled = entry.enabled;
                if (!entry.children.empty())
                {
                    storage.push_back(build(entry.children));
                    spec.sub = storage.back().data();
                    spec.nsub = static_cast<int>(storage.back().size());
                }
                else if (entry.action)
                {
                    auto action = std::make_unique<MenuAction>(MenuAction{this, node, entry.action});
                    spec.data = action.get();
                    spec.fn = [](void* data)
                    {
                        auto* action = static_cast<MenuAction*>(data);
                        if (action->owner->EventEnabled(action->node))
                            action->owner->Queue(action->action);
                    };
                    menuActions_.push_back(std::move(action));
                }
                specs.push_back(spec);
            }
            return specs;
        };
        const auto specs = build(items);
        BK_menubutton_set_items(node, specs.data(), static_cast<int>(specs.size()));
        return node;
    }

  private:
    struct MenuAction
    {
        NativeUi* owner;
        BKNode* node;
        Action action;
    };
    struct EnabledBinding
    {
        bool initial = true, local = true;
        std::vector<std::function<bool()>> predicates;
    };
    struct SyncBinding
    {
        BKNode* node;
        Action action;
    };
    BKContext* context_ = nullptr;
    bool syncing_ = false;
    std::function<void(Action)> defer_;
    std::function<bool()> interacting_;
    std::function<void(Action)> continuousRunner_;
    std::unordered_map<BKNode*, std::function<void(int)>> handlers_;
    std::unordered_map<BKNode*, EnabledBinding> enabled_;
    std::vector<SyncBinding> sync_;
    std::unordered_map<BKNode*, Action> visibilitySync_;
    std::vector<std::unique_ptr<MenuAction>> menuActions_;
    void Queue(Action action)
    {
        if (action && defer_)
            defer_(std::move(action));
    }
    void QueueValue(Action action)
    {
        // The wrapper and the value setter survive a tree rebuild together.
        // The host can group canonical history during a numeric drag without
        // delaying its live document/preview updates until pointer release.
        const auto runner = continuousRunner_;
        Queue(
            [runner, action = std::move(action)]
            {
                if (runner)
                    runner(action);
                else
                    action();
            });
    }
    void Track(BKNode* node, Action update)
    {
        if (node)
            sync_.push_back({node, std::move(update)});
    }
    bool SyncVisible(BKNode* node) const
    {
        for (auto* ancestor = node; ancestor; ancestor = BK_node_parent(ancestor))
        {
            if (std::string_view(BK_node_type(ancestor)) == "panel" && BK_get_num(ancestor, "collapsed") != 0)
                return false;
            auto* parent = BK_node_parent(ancestor);
            bool layoutVisibility = false;
            if (parent)
            {
                const std::string_view type = BK_node_type(parent);
                if (type == "tabs" || type == "sidetabs")
                {
                    const int page = static_cast<int>(BK_get_num(parent, "value"));
                    if (page < 0 || page >= BK_node_child_count(parent) || BK_node_child(parent, page) != ancestor)
                        return false;
                    layoutVisibility = true;
                }
                else if (type == "panel" && BK_node_child(parent, 0) == ancestor)
                    layoutVisibility = BK_get_num(parent, "collapsed") == 0;
            }
            // BUI updates generated page/body visible flags during layout.
            // The new selection/open state is already authoritative before
            // that layout, allowing values to refresh on its first Sync.
            if (BK_get_num(ancestor, "visible") == 0 && (!layoutVisibility || visibilitySync_.contains(ancestor)))
                return false;
        }
        return true;
    }
    EnabledBinding& RegisterEnabled(BKNode* node)
    {
        auto [found, inserted] = enabled_.try_emplace(node);
        if (inserted)
            found->second.initial = found->second.local = BK_get_num(node, "enabled") != 0;
        return found->second;
    }
    bool EffectiveEnabled(BKNode* node) const
    {
        for (auto* ancestor = node; ancestor; ancestor = BK_node_parent(ancestor))
        {
            const auto found = enabled_.find(ancestor);
            if (found != enabled_.end())
            {
                if (!found->second.local)
                    return false;
            }
            else if (BK_get_num(ancestor, "enabled") == 0)
                return false;
        }
        return true;
    }
    bool EventEnabled(BKNode* node) const
    {
        if (!node)
            return false;
        for (auto* ancestor = node; ancestor; ancestor = BK_node_parent(ancestor))
        {
            if (BK_get_num(ancestor, "enabled") == 0 || BK_get_num(ancestor, "visible") == 0)
                return false;
            const auto found = enabled_.find(ancestor);
            if (found != enabled_.end())
                for (const auto& predicate : found->second.predicates)
                    if (!predicate())
                        return false;
        }
        return true;
    }
    bool Editing(BKNode* node) const
    {
        // BK_ime_state consumes host notifications. The node's edit property
        // is a side-effect-free query; numeric scrubs additionally need the
        // host's pointer/gesture state because BUI has no public grab query.
        return BK_get_num(node, "editing") != 0 || (context_ && BK_modal_active(context_) != 0) ||
               (interacting_ && interacting_());
    }
    static void SetText(BKNode* node, const char* key, const std::string& value)
    {
        if (value != BK_get_str(node, key))
            BK_set_str(node, key, value.c_str());
    }
    static void SetNumber(BKNode* node, const char* key, double value)
    {
        if (std::isfinite(value) && BK_get_num(node, key) != value)
            BK_set_num(node, key, value);
    }
};
} // namespace dl64
