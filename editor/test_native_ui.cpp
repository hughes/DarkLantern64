#include "native_ui.h"

#include <iostream>
#include <map>

#define CHECK(value)                                                                                                   \
    do                                                                                                                 \
    {                                                                                                                  \
        if (!(value))                                                                                                  \
        {                                                                                                              \
            std::cerr << __LINE__ << ": " << #value << '\n';                                                           \
            return 1;                                                                                                  \
        }                                                                                                              \
    } while (0)

namespace
{
// A BUI context and widget tree need neither a window nor a raster/GPU device.
// Keep the command queue when replacing the tree, as the editor does at its
// deferred document-mutation boundary.
struct BindingFixture
{
    dl64::NativeUi ui;
    std::vector<dl64::NativeUi::Action> pending;
    BKNode* root = nullptr;
    BKContext* context = nullptr;
    std::string rootType;

    explicit BindingFixture(const char* type = "column") : rootType(type)
    {
        CreateTree();
    }
    ~BindingFixture()
    {
        DestroyTree();
    }
    BindingFixture(const BindingFixture&) = delete;
    BindingFixture& operator=(const BindingFixture&) = delete;

    void CreateTree()
    {
        root = BK_node_new(rootType.c_str());
        context = BK_context_new(root);
        ui.Attach(context, [this](dl64::NativeUi::Action action) { pending.push_back(std::move(action)); });
        BKHost host{};
        host.data = this;
        host.emit = [](void* data, BKNode* node, int kind, void*, double, double)
        { static_cast<BindingFixture*>(data)->ui.Event(node, kind); };
        BK_context_set_host(context, &host);
    }
    void DestroyTree()
    {
        ui.Clear();
        if (context)
        {
            BK_close_popups(context);
            BK_cancel(context, 0);
            BK_focus_node(context, nullptr);
            BK_context_free(context);
            context = nullptr;
        }
        BK_node_free(root);
        root = nullptr;
    }
    void Rebuild()
    {
        DestroyTree();
        CreateTree();
    }
    void Drain()
    {
        std::vector<dl64::NativeUi::Action> ready;
        ready.swap(pending);
        for (auto& action : ready)
            action();
    }
};

int DeferredValuesOutliveTheirWidgets()
{
    BindingFixture fixture;
    std::map<std::string, std::string> names{{"guard-a", "Original"}, {"guard-b", "Other guard"}};
    const std::string editedId = "guard-a";
    std::string selection = editedId;
    double radius = 2;
    bool highlighted = false;
    int nameWrites = 0, radiusWrites = 0, highlightWrites = 0, buttonCalls = 0;
    auto* name = fixture.ui.Entry(
        fixture.root, "Name", [&] { return names.at(editedId); },
        [&, editedId](const std::string& value)
        {
            names.at(editedId) = value;
            ++nameWrites;
        });
    auto* number = fixture.ui.Number(
        fixture.root, "Radius", [&] { return radius; },
        [&](double value)
        {
            radius = value;
            ++radiusWrites;
        });
    auto* toggle = fixture.ui.Toggle(
        fixture.root, "Highlight", [&] { return highlighted; },
        [&](bool value)
        {
            highlighted = value;
            ++highlightWrites;
        });
    auto* button = fixture.ui.Button(fixture.root, "Apply", [&] { ++buttonCalls; });
    fixture.ui.Sync();
    CHECK(fixture.pending.empty());

    // Simulate the host's change notifications, then change the widget values
    // again before freeing the entire original tree.
    BK_set_str(name, "value", "Captured draft");
    CHECK(fixture.ui.Event(name, BK_EV_CHANGE));
    BK_set_num(number, "value", 7.5);
    CHECK(fixture.ui.Event(number, BK_EV_CHANGE));
    BK_set_num(toggle, "value", 1);
    CHECK(fixture.ui.Event(toggle, BK_EV_CHANGE));
    CHECK(fixture.ui.Event(button, BK_EV_CLICK));
    CHECK(fixture.pending.size() == 4);
    CHECK(names.at(editedId) == "Original" && radius == 2 && !highlighted && buttonCalls == 0);
    BK_set_str(name, "value", "Later widget contents");
    BK_set_num(number, "value", 99);
    BK_set_num(toggle, "value", 0);
    selection = "guard-b";
    fixture.Rebuild();
    fixture.ui.Sync();
    fixture.Drain();
    CHECK(selection == "guard-b" && names.at("guard-b") == "Other guard");
    CHECK(names.at(editedId) == "Captured draft" && radius == 7.5 && highlighted);
    CHECK(nameWrites == 1 && radiusWrites == 1 && highlightWrites == 1 && buttonCalls == 1);
    CHECK(fixture.pending.empty());
    fixture.Drain();
    fixture.ui.Sync();
    CHECK(nameWrites == 1 && radiusWrites == 1 && highlightWrites == 1 && buttonCalls == 1);
    CHECK(fixture.pending.empty());
    return 0;
}

int FocusedEditsSurviveModelSync()
{
    BindingFixture fixture;
    std::string title = "Saved title";
    double distance = 3.25;
    int titleWrites = 0, distanceWrites = 0;
    auto* text = fixture.ui.Entry(
        fixture.root, "Title", [&] { return title; },
        [&](const std::string& value)
        {
            title = value;
            ++titleWrites;
        });
    auto* number = fixture.ui.Number(
        fixture.root, "Distance", [&] { return distance; },
        [&](double value)
        {
            distance = value;
            ++distanceWrites;
        });
    fixture.ui.Sync();
    BK_focus_node(fixture.context, text);
    CHECK(BK_focus(fixture.context) == text && BK_get_num(text, "editing") != 0);
    CHECK(BK_key(fixture.context, "Uncommitted title", "", 0));
    CHECK(std::string(BK_get_str(text, "edit")) == "Uncommitted title");
    title = "External title";
    fixture.ui.Sync();
    CHECK(BK_focus(fixture.context) == text);
    CHECK(std::string(BK_get_str(text, "edit")) == "Uncommitted title");
    CHECK(std::string(BK_get_str(text, "value")) == "Saved title");
    CHECK(fixture.pending.empty() && titleWrites == 0);
    CHECK(BK_key(fixture.context, "", "Return", 0));
    CHECK(fixture.pending.size() == 1 && title == "External title");
    fixture.Drain();
    CHECK(title == "Uncommitted title" && titleWrites == 1);

    BK_focus_node(fixture.context, number);
    CHECK(BK_focus(fixture.context) == number && BK_get_num(number, "editing") != 0);
    CHECK(BK_key(fixture.context, "12.75", "", 0));
    CHECK(std::string(BK_get_str(number, "edit")) == "12.75");
    distance = -9;
    fixture.ui.Sync();
    CHECK(BK_focus(fixture.context) == number);
    CHECK(std::string(BK_get_str(number, "edit")) == "12.75");
    CHECK(BK_get_num(number, "value") == 3.25);
    CHECK(fixture.pending.empty() && distanceWrites == 0);
    CHECK(BK_key(fixture.context, "", "Return", 0));
    CHECK(fixture.pending.size() == 1 && distance == -9);
    fixture.Drain();
    fixture.ui.Sync();
    CHECK(distance == 12.75 && distanceWrites == 1);
    CHECK(fixture.pending.empty());

    title = "New external title";
    distance = 6;
    fixture.ui.Sync();
    CHECK(std::string(BK_get_str(text, "value")) == title && BK_get_num(number, "value") == distance);
    CHECK(fixture.pending.empty() && titleWrites == 1 && distanceWrites == 1);
    return 0;
}

int DropdownSelectionUsesIdsAcrossRebuild()
{
    BindingFixture fixture;
    std::string selected = "region-b";
    int writes = 0;
    const auto build = [&](dl64::NativeUi::Options options)
    {
        auto* row = fixture.ui.Choice(
            fixture.root, "Home", std::move(options), [&] { return selected; },
            [&](const std::string& value)
            {
                selected = value;
                ++writes;
            });
        return BK_node_child(row, BK_node_child_count(row) - 1);
    };
    // Equal display names must not collapse distinct canonical IDs.
    auto* original = build({{"region-a", "Room"}, {"region-b", "Room"}});
    fixture.ui.Sync();
    CHECK(BK_get_num(original, "value") == 1 && fixture.pending.empty());
    BK_set_num(original, "value", 0);
    CHECK(fixture.ui.Event(original, BK_EV_CHANGE));
    CHECK(selected == "region-b" && fixture.pending.size() == 1);
    fixture.Rebuild();
    auto* rebuilt = build({{"region-c", "New room"}, {"region-b", "Renamed room"}, {"region-a", "Renamed room"}});
    fixture.ui.Sync();
    CHECK(BK_get_num(rebuilt, "value") == 1);
    fixture.Drain();
    fixture.ui.Sync();
    CHECK(selected == "region-a" && writes == 1 && BK_get_num(rebuilt, "value") == 2);
    CHECK(fixture.pending.empty());
    selected = "removed-region";
    fixture.ui.Sync();
    CHECK(BK_get_num(rebuilt, "value") == -1 && writes == 1 && fixture.pending.empty());
    return 0;
}

int SyncDoesNotConsumeHostImeNotifications()
{
    BindingFixture fixture;
    std::string title = "Title";
    auto* text = fixture.ui.Entry(
        fixture.root, "Title", [&] { return title; }, [&](const std::string& value) { title = value; });
    fixture.ui.Sync();
    BK_focus_node(fixture.context, text);
    fixture.ui.Sync();
    BKImeState state{};
    CHECK(BK_ime_state(fixture.context, &state));
    CHECK(state.enabled && state.restart);
    fixture.ui.Sync();
    CHECK(!BK_ime_state(fixture.context, &state) && state.enabled && !state.restart);
    return 0;
}

int DisabledGroupsProtectTheirDescendants()
{
    BindingFixture fixture;
    bool groupEnabled = false, itemEnabled = true;
    int calls = 0;
    auto* group = fixture.ui.Column(fixture.root);
    fixture.ui.Enabled(group, [&] { return groupEnabled; });
    auto* nested = fixture.ui.Section(group, "Nested controls");
    auto* button = fixture.ui.Button(nested, "Mutate document", [&] { ++calls; }, [&] { return itemEnabled; });
    fixture.ui.Sync();
    CHECK(BK_get_num(button, "enabled") == 0);
    fixture.ui.Event(button, BK_EV_CLICK);
    CHECK(fixture.pending.empty() && calls == 0);
    groupEnabled = true;
    itemEnabled = false;
    fixture.ui.Sync();
    CHECK(BK_get_num(button, "enabled") == 0);
    groupEnabled = false;
    itemEnabled = true;
    fixture.ui.Sync();
    CHECK(BK_get_num(button, "enabled") == 0);
    groupEnabled = true;
    fixture.ui.Sync();
    CHECK(BK_get_num(button, "enabled") != 0);
    fixture.ui.Event(button, BK_EV_CLICK);
    CHECK(fixture.pending.size() == 1 && calls == 0);
    fixture.Drain();
    CHECK(calls == 1 && fixture.pending.empty());
    return 0;
}

int ContinuousValueBoundarySurvivesRebuild()
{
    BindingFixture fixture;
    bool interacting = false, continuous = false;
    std::string title = "Title";
    double number = 2;
    bool toggle = false;
    int runnerCalls = 0, continuousWrites = 0, ordinaryCalls = 0;
    fixture.ui.Attach(
        fixture.context, [&](dl64::NativeUi::Action action) { fixture.pending.push_back(std::move(action)); },
        [&] { return interacting; },
        [&](dl64::NativeUi::Action action)
        {
            const bool previous = continuous;
            struct Guard
            {
                bool& value;
                bool previous;
                ~Guard()
                {
                    value = previous;
                }
            } guard{continuous, previous};
            continuous = true;
            ++runnerCalls;
            action();
        });
    auto* entry = fixture.ui.Entry(
        fixture.root, "Title", [&] { return title; },
        [&](const std::string& value)
        {
            title = value;
            continuousWrites += continuous;
        });
    auto* field = fixture.ui.Number(
        fixture.root, "Number", [&] { return number; },
        [&](double value)
        {
            number = value;
            continuousWrites += continuous;
        });
    auto* checkbox = fixture.ui.Toggle(
        fixture.root, "Toggle", [&] { return toggle; },
        [&](bool value)
        {
            toggle = value;
            ordinaryCalls += !continuous;
        });
    auto* button = fixture.ui.Button(fixture.root, "Apply", [&] { ordinaryCalls += !continuous; });
    fixture.ui.Sync();
    interacting = true;
    BK_set_num(field, "value", 7);
    fixture.ui.Sync();
    CHECK(BK_get_num(field, "value") == 7 && number == 2);
    CHECK(fixture.ui.Event(field, BK_EV_CHANGE));
    BK_set_str(entry, "value", "Draft");
    CHECK(fixture.ui.Event(entry, BK_EV_CHANGE));
    BK_set_num(checkbox, "value", 1);
    CHECK(fixture.ui.Event(checkbox, BK_EV_CHANGE));
    CHECK(fixture.ui.Event(button, BK_EV_CLICK));
    CHECK(fixture.pending.size() == 4 && runnerCalls == 0);

    // Pointer release and a rebuild occur before the final queued value is
    // applied. Its captured runner still identifies it as a continuous edit.
    interacting = false;
    fixture.Rebuild();
    fixture.Drain();
    CHECK(number == 7 && title == "Draft" && toggle);
    CHECK(runnerCalls == 2 && continuousWrites == 2 && ordinaryCalls == 2 && !continuous);
    CHECK(fixture.pending.empty());
    fixture.Drain();
    CHECK(runnerCalls == 2 && continuousWrites == 2 && ordinaryCalls == 2);
    return 0;
}

int DetailSectionsHonorTheirInitialVisibility()
{
    BindingFixture fixture;
    auto* closedBody = fixture.ui.Section(fixture.root, "Detailed report", false);
    auto* openBody = fixture.ui.Section(fixture.root, "Summary", true);
    auto* closedPanel = BK_node_parent(closedBody);
    auto* openPanel = BK_node_parent(openBody);
    CHECK(std::string(BK_node_type(closedPanel)) == "panel");
    CHECK(BK_get_num(closedPanel, "collapsed") != 0);
    CHECK(BK_get_num(openPanel, "collapsed") == 0);
    fixture.ui.Label(closedBody, "Report contents");
    fixture.ui.Sync();
    CHECK(BK_get_num(closedPanel, "collapsed") != 0);
    CHECK(BK_get_num(openPanel, "collapsed") == 0 && fixture.pending.empty());
    return 0;
}

int HiddenBindingsRefreshOnTheirFirstVisibleSync()
{
    BindingFixture fixture;
    std::string model = "Original";
    bool reveal = false, enabled = true;
    int detailReads = 0, firstReads = 0, secondReads = 0, hiddenReads = 0, gateReads = 0;
    auto* details = fixture.ui.Section(fixture.root, "Expensive diagnostics", false);
    auto* detailText = fixture.ui.Text(details,
                                       [&]
                                       {
                                           ++detailReads;
                                           return model;
                                       });
    auto* panel = BK_node_parent(details);
    auto* tabs = fixture.ui.Node(fixture.root, "tabs");
    const char* titles[] = {"First", "Second"};
    BK_set_strs(tabs, "items", titles, 2);
    auto* first = fixture.ui.Column(tabs);
    auto* second = fixture.ui.Column(tabs);
    auto* firstText = fixture.ui.Text(first,
                                      [&]
                                      {
                                          ++firstReads;
                                          return model;
                                      });
    auto* secondText = fixture.ui.Text(second,
                                       [&]
                                       {
                                           ++secondReads;
                                           return model;
                                       });
    auto* hidden = fixture.ui.Column(fixture.root);
    fixture.ui.Visible(hidden, [&] { return reveal; });
    auto* hiddenText = fixture.ui.Text(hidden,
                                       [&]
                                       {
                                           ++hiddenReads;
                                           return model;
                                       });
    auto* button = fixture.ui.Button(
        hidden, "Apply", [] {},
        [&]
        {
            ++gateReads;
            return enabled;
        });
    fixture.ui.Sync();
    CHECK(detailReads == 0 && firstReads == 1 && secondReads == 0 && hiddenReads == 0);
    CHECK(std::string(BK_get_str(firstText, "text")) == "Original");
    CHECK(gateReads == 1 && BK_get_num(button, "enabled") != 0);

    model = "Latest external model";
    reveal = true;
    enabled = false;
    BK_set_num(panel, "collapsed", 0);
    BK_set_num(tabs, "value", 1);
    // These generated flags still describe the preceding layout. A newly
    // opened panel/selected page must receive fresh values before layout.
    BK_set_num(details, "visible", 0);
    BK_set_num(second, "visible", 0);
    fixture.ui.Sync();
    CHECK(detailReads == 1 && firstReads == 1 && secondReads == 1 && hiddenReads == 1);
    CHECK(std::string(BK_get_str(detailText, "text")) == model);
    CHECK(std::string(BK_get_str(secondText, "text")) == model);
    CHECK(std::string(BK_get_str(hiddenText, "text")) == model);
    CHECK(BK_get_num(panel, "collapsed") == 0 && BK_get_num(tabs, "value") == 1);
    CHECK(gateReads == 2 && BK_get_num(button, "enabled") == 0);

    reveal = false;
    enabled = true;
    BK_set_num(panel, "collapsed", 1);
    BK_set_num(tabs, "value", 0);
    fixture.ui.Sync();
    CHECK(detailReads == 1 && firstReads == 2 && secondReads == 1 && hiddenReads == 1);
    CHECK(gateReads == 3 && BK_get_num(button, "enabled") != 0);
    CHECK(fixture.pending.empty());
    return 0;
}

int InspectorScrollFillsItsTabPage()
{
    BindingFixture fixture("screen");
    auto* viewport = fixture.ui.Node(fixture.root, "area");
    CHECK(BK_area_split(viewport, BK_AXIS_V, .18f));
    auto* inspector = BK_area_split(viewport, BK_AXIS_V, .66f);
    CHECK(inspector);
    auto* tabs = fixture.ui.Node(inspector, "tabs");
    const char* titles[] = {"Inspector"};
    BK_set_strs(tabs, "items", titles, 1);
    auto* page = fixture.ui.Column(tabs);
    auto* scroll = fixture.ui.Node(page, "scroll");
    auto* body = fixture.ui.Column(scroll);
    fixture.ui.Label(body, "rotated-crate (static)");
    auto* edit = fixture.ui.Column(body);
    dl64::NativeUi::Vector position{-5, .65, 5}, rotation{0, 15, 0}, scale{1, 1, 1};
    auto* positionBody =
        fixture.ui.Vec3(edit, "position", [&] { return position; }, [&](const auto& value) { position = value; });
    fixture.ui.Vec3(edit, "rotation", [&] { return rotation; }, [&](const auto& value) { rotation = value; });
    auto* scaleBody = fixture.ui.Vec3(edit, "scale", [&] { return scale; }, [&](const auto& value) { scale = value; });
    fixture.ui.Sync();
    BK_configure(fixture.context, 1440, 960);
    int pageRect[4]{}, scrollRect[4]{}, zRect[4]{}, scaleZRect[4]{};
    BK_node_rect(page, pageRect);
    BK_node_rect(scroll, scrollRect);
    BK_node_rect(BK_node_child(positionBody, 2), zRect);
    CHECK(pageRect[3] > 850);
    // A scroll's natural height is only five widget rows. A page column gives
    // it that height until workspace layout explicitly requests spare space.
    CHECK(scrollRect[3] < 150);
    const int initialHeight = scrollRect[3];
    CHECK(zRect[1] + zRect[3] > scrollRect[1] + scrollRect[3]);

    BK_set_num(scroll, "fill", 1);
    // Configure performs layout when size changes; no raster/device is needed.
    BK_configure(fixture.context, 1441, 960);
    BK_configure(fixture.context, 1440, 960);
    BK_node_rect(page, pageRect);
    BK_node_rect(scroll, scrollRect);
    BK_node_rect(BK_node_child(positionBody, 2), zRect);
    BK_node_rect(BK_node_child(scaleBody, 2), scaleZRect);
    CHECK(scrollRect[3] == pageRect[3] && scrollRect[3] > 850);
    std::cout << "Inspector scroll viewport: " << initialHeight << " -> " << scrollRect[3] << " pixels with fill\n";
    CHECK(zRect[3] > 0 && zRect[1] >= scrollRect[1]);
    CHECK(zRect[1] + zRect[3] <= scrollRect[1] + scrollRect[3]);
    CHECK(scaleZRect[3] > 0 && scaleZRect[1] > zRect[1]);
    CHECK(scaleZRect[1] + scaleZRect[3] <= scrollRect[1] + scrollRect[3]);

    // Longer inspector contents stay reachable through the same full-height
    // scroll rather than changing the page's available viewport.
    for (int index = 0; index < 80; ++index)
        fixture.ui.Label(body, "Additional inspector property " + std::to_string(index));
    auto* last = fixture.ui.Label(body, "Final inspector property");
    BK_configure(fixture.context, 1441, 960);
    BK_configure(fixture.context, 1440, 960);
    int lastRect[4]{};
    BK_node_rect(last, lastRect);
    CHECK(lastRect[1] > scrollRect[1] + scrollRect[3]);
    BK_scroll_px(fixture.context, scrollRect[0] + 20, scrollRect[1] + 20, 0, -10000, 0);
    BK_configure(fixture.context, 1441, 960);
    BK_configure(fixture.context, 1440, 960);
    BK_node_rect(last, lastRect);
    CHECK(lastRect[1] + lastRect[3] <= scrollRect[1] + scrollRect[3]);
    CHECK(lastRect[1] >= scrollRect[1] && fixture.pending.empty());
    return 0;
}

int ToggleCaptionsParticipateInLayoutAndAccessibility()
{
    BindingFixture fixture;
    bool highlighted = false;
    auto* row = fixture.ui.Row(fixture.root);
    auto* named =
        fixture.ui.Toggle(row, "Loot highlight", [&] { return highlighted; }, [&](bool value) { highlighted = value; });
    auto* button = fixture.ui.Button(row, "rotated-crate (static)", [] {});
    auto* bare = fixture.ui.Toggle(fixture.root, "", [] { return false; }, [](bool) {});
    fixture.ui.Sync();
    CHECK(std::string(BK_get_str(named, "label")) == "Loot highlight");
    int namedSize[2]{}, bareSize[2]{};
    BK_node_natural(named, namedSize);
    BK_node_natural(bare, bareSize);
    CHECK(namedSize[0] > bareSize[0] && namedSize[1] == bareSize[1]);
    BK_configure(fixture.context, 400, 160);
    int namedRect[4]{}, buttonRect[4]{};
    BK_node_rect(named, namedRect);
    BK_node_rect(button, buttonRect);
    CHECK(namedRect[2] == namedSize[0] && buttonRect[2] > namedRect[2]);
    const BKA11yNode* nodes = nullptr;
    // The public label and measured/layout widths above are always checked.
    // Native accessibility trees are an optional BUI build feature.
    if (BK_a11y_supported())
    {
        const int count = BK_a11y_tree(fixture.context, "Inspector", &nodes, nullptr);
        bool found = false;
        for (int index = 0; index < count; ++index)
            if (nodes[index].role == BK_ROLE_CHECKBOX && nodes[index].name &&
                std::string(nodes[index].name) == "Loot highlight")
            {
                CHECK((nodes[index].flags & BK_A11Y_CHECKABLE) != 0);
                CHECK((nodes[index].flags & BK_A11Y_CHECKED) == 0);
                found = true;
            }
        CHECK(found);
    }
    BK_set_num(named, "value", 1);
    CHECK(fixture.ui.Event(named, BK_EV_CHANGE));
    fixture.Drain();
    fixture.ui.Sync();
    CHECK(highlighted && fixture.pending.empty());
    if (BK_a11y_supported())
    {
        const int updatedCount = BK_a11y_tree(fixture.context, "Inspector", &nodes, nullptr);
        bool found = false;
        for (int index = 0; index < updatedCount; ++index)
            if (nodes[index].role == BK_ROLE_CHECKBOX && nodes[index].name &&
                std::string(nodes[index].name) == "Loot highlight")
            {
                CHECK((nodes[index].flags & BK_A11Y_CHECKED) != 0);
                found = true;
            }
        CHECK(found);
    }
    return 0;
}

int AreaViewsPreserveScrollAndSectionOverrides()
{
    BindingFixture fixture("scroll");
    dl64::NativeUi::AreaView view;
    const auto build = [&](bool changed)
    {
        auto* body = fixture.ui.Column(fixture.root);
        if (changed)
            fixture.ui.Label(body, "New status message");
        auto* first = fixture.ui.Section(body, "Region A", false);
        auto* second = fixture.ui.Section(body, "Region B", changed);
        auto* firstBounds = fixture.ui.Section(first, "Bounds", false);
        auto* secondBounds = fixture.ui.Section(second, "Bounds", false);
        auto* before = fixture.ui.Section(body, "Details");
        auto* after = fixture.ui.Section(body, "Details");
        for (int i = 0; i < 40; ++i)
            fixture.ui.Label(body, "More settings");
        return std::array{BK_node_parent(first),       BK_node_parent(second), BK_node_parent(firstBounds),
                          BK_node_parent(secondBounds), BK_node_parent(before), BK_node_parent(after)};
    };
    auto panels = build(false);
    BK_set_num(panels[0], "collapsed", 0);
    BK_set_num(panels[2], "collapsed", 0);
    BK_set_num(panels[5], "collapsed", 1);
    BK_configure(fixture.context, 360, 200);
    BK_scroll_px(fixture.context, 20, 20, 0, -130, 0);
    const auto offset = BK_get_num(fixture.root, "scroll");
    CHECK(offset > 0);
    view.Capture(fixture.root);
    auto clone = view;
    fixture.Rebuild();
    panels = build(true);
    view.Restore(fixture.root);
    BK_configure(fixture.context, 360, 200);
    CHECK(BK_get_num(fixture.root, "scroll") == offset);
    CHECK(!BK_get_num(panels[0], "collapsed"));
    CHECK(!BK_get_num(panels[1], "collapsed")); // Newly selected region opens.
    CHECK(!BK_get_num(panels[2], "collapsed") && BK_get_num(panels[3], "collapsed"));
    CHECK(!BK_get_num(panels[4], "collapsed") && BK_get_num(panels[5], "collapsed"));
    BK_set_num(panels[5], "collapsed", 0);
    view.Capture(fixture.root);
    fixture.Rebuild();
    panels = build(true);
    view.Restore(fixture.root);
    CHECK(!BK_get_num(panels[5], "collapsed"));
    clone.Restore(fixture.root);
    CHECK(BK_get_num(panels[5], "collapsed"));
    fixture.Rebuild();
    fixture.ui.Label(fixture.root, "Short content");
    view.Restore(fixture.root);
    BK_configure(fixture.context, 360, 200);
    CHECK(BK_get_num(fixture.root, "scroll") == 0 && fixture.pending.empty());
    return 0;
}

int HeaderControlsUseTheirMeasuredWidths()
{
    BindingFixture fixture("row");
    auto* file = fixture.ui.Menu(fixture.root, "File", {{"Save", "", [] {}}});
    auto* build = fixture.ui.Menu(fixture.root, "Build and run", {{"Build", "", [] {}}});
    auto* play = dl64::NativeUi::ContentSized(fixture.ui.Button(fixture.root, "Play", [] {}));
    auto* title = dl64::NativeUi::ContentSized(fixture.ui.Text(fixture.root, [] { return "Guard workshop"; }));
    fixture.ui.Sync();
    BK_configure(fixture.context, 1440, 40);
    int previousRight = 0;
    for (auto* node : {file, build, play, title})
    {
        int natural[2]{}, rect[4]{};
        BK_node_natural(node, natural);
        BK_node_rect(node, rect);
        CHECK(BK_get_num(node, "weight") == 0);
        CHECK(rect[2] == natural[0] && rect[2] > 0 && rect[2] < 360);
        CHECK(rect[0] >= previousRight);
        previousRight = rect[0] + rect[2];
    }
    int fileRect[4]{}, buildRect[4]{};
    BK_node_rect(file, fileRect);
    BK_node_rect(build, buildRect);
    CHECK(buildRect[2] > fileRect[2]);
    CHECK(previousRight < 1440);
    CHECK(fixture.pending.empty());
    return 0;
}

int AreaDropdownIsDirectAndPreservesCanonicalChoices()
{
    BindingFixture fixture("row");
    std::string family = "inspector";
    int changes = 0;
    auto* selector = fixture.ui.Dropdown(
        fixture.root, {{"objects", "Scene"}, {"inspector", "Scene"}, {"viewport", "Viewport"}}, [&] { return family; },
        [&](const std::string& value)
        {
            family = value;
            ++changes;
        });
    fixture.ui.Sync();
    CHECK(BK_node_child_count(fixture.root) == 1 && BK_node_child(fixture.root, 0) == selector);
    CHECK(std::string(BK_node_type(selector)) == "dropdown" && BK_get_num(selector, "value") == 1);
    BK_set_num(selector, "value", -1);
    CHECK(fixture.ui.Event(selector, BK_EV_CHANGE));
    CHECK(fixture.pending.empty());
    BK_set_num(selector, "value", 3);
    CHECK(fixture.ui.Event(selector, BK_EV_CHANGE));
    CHECK(fixture.pending.empty());
    BK_set_num(selector, "value", 0);
    CHECK(fixture.ui.Event(selector, BK_EV_CHANGE));
    CHECK(family == "inspector" && fixture.pending.size() == 1);
    fixture.ui.ForgetSubtree(selector);
    BK_node_free(selector);
    fixture.ui.Sync();
    fixture.Drain();
    CHECK(family == "objects" && changes == 1 && fixture.pending.empty());
    return 0;
}

int ClosingAnAreaReleasesOnlyItsBindingsAndPopups()
{
    BindingFixture fixture;
    auto* area = fixture.ui.Column(fixture.root);
    auto* sibling = fixture.ui.Column(fixture.root);
    int removedReads = 0, retainedReads = 0, changed = 0, siblingClicks = 0;
    std::string name = "Guard";
    auto* entry = fixture.ui.Entry(
        area, "Name",
        [&]
        {
            ++removedReads;
            return name;
        },
        [&](const std::string& value)
        {
            name = value;
            ++changed;
        });
    fixture.ui.Visible(area,
                       [&]
                       {
                           ++removedReads;
                           return true;
                       });
    fixture.ui.Enabled(area,
                       [&]
                       {
                           ++removedReads;
                           return true;
                       });
    auto* menu = fixture.ui.Menu(area, "Actions", {{"Apply", "", [&] { ++changed; }}});
    fixture.ui.Text(sibling,
                    [&]
                    {
                        ++retainedReads;
                        return "Other area";
                    });
    auto* retained = fixture.ui.Button(sibling, "Keep working", [&] { ++siblingClicks; });
    fixture.ui.Sync();
    BK_configure(fixture.context, 800, 500);
    BK_set_str(entry, "value", "Captured name");
    CHECK(fixture.ui.Event(entry, BK_EV_CHANGE) && fixture.pending.size() == 1);
    int menuRect[4]{};
    BK_node_rect(menu, menuRect);
    CHECK(menuRect[2] > 0 && menuRect[3] > 0);
    BK_press(fixture.context, menuRect[0] + menuRect[2] / 2, menuRect[1] + menuRect[3] / 2, 0);
    BK_release(fixture.context, menuRect[0] + menuRect[2] / 2, menuRect[1] + menuRect[3] / 2, 0);
    CHECK(BK_popup_count(fixture.context) > 0);
    CHECK(BK_popup_owner(fixture.context, 0) == menu);
    fixture.ui.ForgetSubtree(area);
    CHECK(BK_popup_count(fixture.context) == 0);
    const int stoppedReads = removedReads, oldRetainedReads = retainedReads;
    CHECK(!fixture.ui.Event(entry, BK_EV_CHANGE));
    BK_node_free(area);
    fixture.ui.Sync();
    CHECK(removedReads == stoppedReads && retainedReads > oldRetainedReads);
    fixture.Drain();
    CHECK(name == "Captured name" && changed == 1);
    CHECK(fixture.ui.Event(retained, BK_EV_CLICK));
    fixture.Drain();
    CHECK(siblingClicks == 1 && fixture.pending.empty());

    // Focused edits must not leave the context pointing into a closed area,
    // nor emit an additional document write during teardown.
    auto* focusedArea = fixture.ui.Column(fixture.root);
    auto* focused = fixture.ui.Entry(focusedArea, "Name", [&] { return name; }, [&](const std::string&) { ++changed; });
    fixture.ui.Sync();
    BK_focus_node(fixture.context, focused);
    CHECK(BK_focus(fixture.context) == focused);
    fixture.ui.ForgetSubtree(focusedArea);
    CHECK(BK_focus(fixture.context) == nullptr && fixture.pending.empty());
    BK_node_free(focusedArea);
    fixture.ui.Sync();
    CHECK(changed == 1);
    return 0;
}
} // namespace

int main()
{
    CHECK(DeferredValuesOutliveTheirWidgets() == 0);
    CHECK(FocusedEditsSurviveModelSync() == 0);
    CHECK(DropdownSelectionUsesIdsAcrossRebuild() == 0);
    CHECK(SyncDoesNotConsumeHostImeNotifications() == 0);
    CHECK(DisabledGroupsProtectTheirDescendants() == 0);
    CHECK(ContinuousValueBoundarySurvivesRebuild() == 0);
    CHECK(DetailSectionsHonorTheirInitialVisibility() == 0);
    CHECK(HiddenBindingsRefreshOnTheirFirstVisibleSync() == 0);
    CHECK(InspectorScrollFillsItsTabPage() == 0);
    CHECK(ToggleCaptionsParticipateInLayoutAndAccessibility() == 0);
    CHECK(AreaViewsPreserveScrollAndSectionOverrides() == 0);
    CHECK(HeaderControlsUseTheirMeasuredWidths() == 0);
    CHECK(AreaDropdownIsDirectAndPreservesCanonicalChoices() == 0);
    CHECK(ClosingAnAreaReleasesOnlyItsBindingsAndPopups() == 0);
    std::cout << "Native UI: deferred values survive rebuilds; focused edits, stable IDs, IME notifications and "
                 "disabled groups preserved\n";
    return 0;
}
