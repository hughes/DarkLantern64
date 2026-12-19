dl64::NativeUi nativeUi_;
std::shared_ptr<NativeEditorExtension> nativeExtension_;
struct NativePanelState
{
    BKNode* area = nullptr;
    BKNode* body = nullptr;
    BKNode* tabs = nullptr;
    int index = 0;
};
std::map<std::string, NativePanelState> nativePanels_;
BKContext* nativeContext_ = nullptr;
BKNode* nativeViewport_ = nullptr;
std::string nativeSignature_, nativeTab_ = "Inspector";
bool nativeRebuildRequested_ = true, nativeContinuousAction_ = false;

bool NativeConfirmation() const
{
    return showUnsaved_ || showNew_ || showDelete_;
}
void RebuildNativeUi()
{
    nativeRebuildRequested_ = true;
}
BKNode* NativePanel(const std::string& name)
{
    const auto found = nativePanels_.find(name);
    return found == nativePanels_.end() ? nullptr : found->second.body;
}
std::string NativeWorkspaceSignature() const
{
    Json selected = Json::object();
    if (document_.contains("entities"))
        for (const auto& row : document_.at("entities"))
            if (row.value("id", std::string()) == selected_)
            {
                selected = row;
                break;
            }
    return Json{{"source", source_.filename().string()},
                {"selection", selected_},
                {"selected", selected},
                {"revision", history_.Revision()},
                {"entities", document_.contains("entities") ? document_.at("entities").size() : 0},
                {"materials", document_.contains("materials") ? document_.at("materials").size() : 0},
                {"panels", panels_},
                {"playing", engine_.IsPlaying()},
                {"paused", engine_.IsPlayPaused()},
                {"busy", Busy()},
                {"pending", pendingAction_},
                {"dialogs", {showUnsaved_, showNew_, showDelete_}},
                {"focus", focusPanel_},
                {"levels", catalog_.contains("levels") ? catalog_.at("levels").size() : 0}}
        .dump();
}
void RefreshNativeWorkspace()
{
    const auto key = NativeWorkspaceSignature();
    if ((nativeRebuildRequested_ || key != nativeSignature_) && !engine_.IsEditorInteractionActive())
    {
        nativeSignature_ = key;
        nativeRebuildRequested_ = false;
        engine_.RequestNativeEditorRebuild();
    }
}
void BuildNativeMenu(BKNode* header)
{
    using Item = dl64::NativeUi::MenuItem;
    const bool playing = engine_.IsPlaying(),
               locked = playing || Busy() || !pendingAction_.empty() || NativeConfirmation();
    auto command = [this](std::string op, Json args = Json::object())
    { return [this, op = std::move(op), args = std::move(args)] { AuthorCommand(op, args); }; };
    std::vector<Item> open;
    for (const auto& level : catalog_.at("levels"))
    {
        const std::string file = level.at("file");
        open.push_back({LevelLabel(level.value("title", file)), "",
                        [this, file] { QueueAction({{"op", "open"}, {"file", file}}); }, !locked});
    }
    nativeUi_.Menu(header, "File",
                   {{"Levels...", "", [this] { ShowPanel("Levels"); }, !locked},
                    {"Open level", "", {}, !locked, -1, std::move(open)},
                    {"New level...", "",
                     [this]
                     {
                         newDuplicate_ = false;
                         showNew_ = true;
                     },
                     !locked},
                    {"Duplicate level...", "",
                     [this]
                     {
                         newDuplicate_ = true;
                         showNew_ = true;
                     },
                     !locked},
                    {"Save + Cook", "Ctrl+S", [this] { Save(false); }, !locked},
                    {"Reload level", "Ctrl+R",
                     [this] { QueueAction({{"op", "open"}, {"file", source_.filename().string()}}); }, !locked},
                    {"Exit", "", [this] { QueueAction({{"op", "close"}}); }, !Busy()}});
    nativeUi_.Menu(header, "Edit",
                   {{"Undo", "Ctrl+Z", command("undo"), !locked && history_.CanUndo()},
                    {"Redo", "Ctrl+Y", command("redo"), !locked && history_.CanRedo()},
                    {"Duplicate selection", "Shift+D", command("duplicate_entities"), !locked && !selected_.empty()},
                    {"Delete selection", "X", command("delete_entities"), !locked && !selected_.empty()}});
    std::vector<Item> create{{"Blockout & groups...", "", [this] { ShowPanel("Blockout & Groups"); }, !locked},
                             {"Assets...", "", [this] { ShowPanel("Assets"); }, !locked},
                             {"Enemy", "", [this] { AddEnemy(Json::object()); }, !locked},
                             {"Waypoint", "", [this] { AddWaypoint(Json::object()); }, !locked}};
    for (const char* kind : {"door", "control", "loot", "objective", "light"})
        create.push_back({kind, "", command("add_game_object", {{"kind", kind}}), !locked});
    nativeUi_.Menu(header, "Create", create);
    std::vector<Item> windows;
    for (const auto& [name, visible] : panels_)
        windows.push_back({name, "", [this, name] { ShowPanel(name, !panels_.at(name)); },
                           !playing || name == "Play Inspector" || name == "Project Status", visible ? 1 : 0});
    windows.push_back({"Restore default workspace", "", [this]
                       {
                           ResetWorkspace();
                           RebuildNativeUi();
                       }});
    nativeUi_.Menu(header, "Window", windows);
    std::vector<Item> modes;
    for (int i = 0; i < static_cast<int>(TransformMode::COUNT); ++i)
    {
        const auto mode = static_cast<TransformMode>(i);
        modes.push_back({std::string(TransformModeNames[i]), "", [this, mode] { engine_.SetEditorTransformMode(mode); },
                         !playing, engine_.GetEditorTransformMode() == mode ? 1 : 0});
    }
    nativeUi_.Menu(
        header, "View",
        {{"Transform mode", "Ctrl+T", {}, !playing, -1, std::move(modes)},
         {"Collision proxies", "", [this] { debugCollision_ = !debugCollision_; }, true, debugCollision_ ? 1 : 0},
         {"Guard sight", "", [this] { debugSight_ = !debugSight_; }, true, debugSight_ ? 1 : 0}});
    nativeUi_.Menu(header, "Build",
                   {{"Build ROM", "", [this] { Save(true); }, !locked},
                    {"Run level in Ares", "", [this] { Save(true, {}, "level"); }, !locked},
                    {"Run game menu in Ares", "", [this] { Save(true, {}, "menu"); }, !locked},
                    {"Build diagnostics...", "", [this] { ShowPanel("Build & Diagnostics"); }}});
    nativeUi_.Menu(header, "Help",
                   {{"Project status", "", [this] { ShowPanel("Project Status"); }},
                    {"Controls", "", [this] { ShowPanel("Controls"); }}});
    if (!playing)
        nativeUi_.Button(
            header, "Play",
            [this]
            {
                nativeStart_ = testStart_;
                nativeRequested_ = true;
            },
            [this] { return !Busy() && pendingAction_.empty(); });
    else
    {
        nativeUi_.Button(header, engine_.IsPlayPaused() ? "Resume" : "Pause",
                         [this] { engine_.SetPlayPaused(!engine_.IsPlayPaused()); });
        nativeUi_.Button(header, "Step", [this] { engine_.StepPlayMode(); }, [this] { return engine_.IsPlayPaused(); });
        nativeUi_.Button(header, "Restart", [this] { NativeCommand("restart_play", Json::object()); });
        nativeUi_.Button(header, "Stop", [this] { engine_.ExitPlayMode(); });
        nativeUi_.Button(header, "Inspect", [this] { ShowPanel("Play Inspector"); });
    }
    nativeUi_.Text(header,
                   [this]
                   {
                       return LevelLabel(document_.value("title", std::string())) + (dirty_ ? " *" : "") +
                              (Busy() ? " | Working..." : "");
                   });
}
void BuildNativeWorkspace(NativeEditorHost& host)
{
    nativeContext_ = host.context;
    nativeUi_.Attach(
        host.context,
        [this](dl64::NativeUi::Action action)
        {
            Defer(
                [this, action = std::move(action)]
                {
                    action();
                    RebuildNativeUi();
                });
        },
        [this] { return engine_.IsEditorInteractionActive(); },
        [this](dl64::NativeUi::Action action)
        {
            nativeContinuousAction_ = true;
            try
            {
                action();
            }
            catch (...)
            {
                nativeContinuousAction_ = false;
                throw;
            }
            nativeContinuousAction_ = false;
        });
    BK_set_num(host.screen, "events", 1);
    BK_set_num(host.header, "events", 1);
    BuildNativeMenu(host.header);
    const bool playing = engine_.IsPlaying(), confirm = NativeConfirmation();
    auto* viewArea = nativeUi_.Node(host.screen, "area");
    BK_set_str(viewArea, "editor", "Viewport");
    if (panels_.at("Objects") && !playing && !confirm)
    {
        auto* area = BK_area_split(viewArea, BK_AXIS_V, .18f);
        BK_set_str(area, "editor", "Objects");
        nativeUi_.Label(nativeUi_.Node(area, "areaheader"), "Objects");
        auto* body = nativeUi_.Column(nativeUi_.Node(area, "scroll"));
        nativePanels_["Objects"] = {area, body, nullptr, 0};
    }
    std::vector<std::string> right;
    if (confirm)
        right.push_back("Levels");
    else
        for (const char* name : {"Inspector", "Levels", "Blockout & Groups", "Assets", "Environment", "Animation",
                                 "Streaming", "Play Inspector", "Build & Diagnostics", "Project Status", "Audio Memory",
                                 "Renderer resources", "Controls"})
            if (panels_.at(name) && (!playing || std::string(name) == "Play Inspector" ||
                                     std::string(name) == "Project Status" || std::string(name) == "Controls"))
                right.emplace_back(name);
    if (!right.empty())
    {
        auto* area = BK_area_split(viewArea, BK_AXIS_V, .66f);
        BK_set_str(area, "editor", "Inspector");
        auto* tabs = nativeUi_.Node(area, "tabs");
        std::vector<const char*> labels;
        for (const auto& name : right)
            labels.push_back(name.c_str());
        BK_set_strs(tabs, "items", labels.data(), static_cast<int>(labels.size()));
        const auto focus = std::find(right.begin(), right.end(), focusPanel_.empty() ? nativeTab_ : focusPanel_);
        BK_set_num(tabs, "value", focus == right.end() ? 0 : focus - right.begin());
        for (size_t i = 0; i < right.size(); ++i)
        {
            auto* page = nativeUi_.Column(tabs);
            auto* scroll = nativeUi_.Node(page, "scroll");
            BK_set_num(scroll, "fill", 1);
            auto* body = nativeUi_.Column(scroll);
            nativePanels_[right[i]] = {area, body, tabs, static_cast<int>(i)};
        }
        focusPanel_.clear();
    }
    host.AddViewport(viewArea, 0);
    // AddViewport inserts the only custom node into this area.
    for (int i = 0; i < BK_node_child_count(viewArea); ++i)
    {
        auto* node = BK_node_child(viewArea, i);
        if (std::string_view(BK_node_type(node)) == "custom")
            nativeViewport_ = node;
    }
    nativePanels_["Viewport"] = {viewArea, nativeViewport_, nullptr, 0};
    if (confirm)
        BuildNativeLevelDialogs(NativePanel("Levels"));
    else
    {
        BuildNativeAuthoring();
        BuildNativeStreaming();
        BuildNativeDiagnostics();
        BuildNativeResources();
    }
    nativeUi_.Sync();
    nativeSignature_ = NativeWorkspaceSignature();
    nativeRebuildRequested_ = false;
}
void FinishNativeWorkspace(NativeEditorHost& host)
{
    host.editingEnabled = !Busy() && pendingAction_.empty() && !NativeConfirmation();
    UpdateStreamObjectSelection();
    if (!engine_.IsPlaying())
    {
        if (selected_.empty())
            selection_.clear();
        else if (!selection_.contains(selected_))
        {
            selection_.clear();
            selection_.insert(selected_);
        }
        std::optional<EntityId> selected;
        for (const auto& [id, name] : previewIds_)
            if (name == selected_)
            {
                selected = id;
                break;
            }
        engine_.SetEditorSelection(Busy() ? std::nullopt : streamBoundsHandle_ ? streamBoundsHandle_ : selected);
    }
    for (const auto& [name, state] : nativePanels_)
        if (state.tabs && static_cast<int>(BK_get_num(state.tabs, "value")) == state.index)
            nativeTab_ = name;
    const auto state = Json(panels_).dump();
    if (state != savedPanels_)
        try
        {
            AtomicWrite(queue_ / "workspace-v2.json", state);
            savedPanels_ = state;
        }
        catch (const std::exception& error)
        {
            status_ = error.what();
        }
    nativeUi_.Sync();
}
bool NativeWorkspaceEvent(const NativeEditorEvent& event)
{
    if (event.kind == BK_EV_KEY && event.ref)
    {
        const std::string key(static_cast<const char*>(event.ref));
        const auto tab = key.find('\t');
        const std::string symbol = tab == std::string::npos ? key : key.substr(tab + 1);
        const int mods = static_cast<int>(event.a);
        const bool control = mods & BK_CTRL;
        if (!engine_.IsEditorInteractionActive() && !engine_.IsPlaying() && !Busy() && pendingAction_.empty() &&
            !NativeConfirmation())
        {
            std::function<void()> action;
            if (control && (symbol == "z" || symbol == "Z"))
                action = [this, mods] { AuthorCommand(mods & BK_SHIFT ? "redo" : "undo", Json::object()); };
            else if (control && (symbol == "y" || symbol == "Y"))
                action = [this] { AuthorCommand("redo", Json::object()); };
            else if (control && (symbol == "s" || symbol == "S"))
                action = [this] { Save(false); };
            else if (control && (symbol == "r" || symbol == "R"))
                action = [this] { QueueAction({{"op", "open"}, {"file", source_.filename().string()}}); };
            else if (control && (symbol == "t" || symbol == "T"))
                action = [this]
                {
                    engine_.SetEditorTransformMode(
                        static_cast<TransformMode>((static_cast<int>(engine_.GetEditorTransformMode()) + 1) %
                                                   static_cast<int>(TransformMode::COUNT)));
                };
            else if ((mods & BK_SHIFT) && (symbol == "d" || symbol == "D"))
                action = [this] { AuthorCommand("duplicate_entities", Json::object()); };
            else if (symbol == "Delete" || symbol == "x" || symbol == "X")
                action = [this] { AuthorCommand("delete_entities", Json::object()); };
            if (action)
            {
                BK_key_taken(nativeContext_);
                Defer(
                    [this, action = std::move(action)]
                    {
                        action();
                        RebuildNativeUi();
                    });
                return true;
            }
        }
    }
    return nativeUi_.Event(event.node, event.kind);
}
void ConfigureNativeWorkspace()
{
    nativeExtension_ = std::make_shared<NativeEditorExtension>();
    nativeExtension_->build = [this](NativeEditorHost& host) { BuildNativeWorkspace(host); };
    nativeExtension_->update = [this](NativeEditorHost& host) { FinishNativeWorkspace(host); };
    nativeExtension_->event = [this](const NativeEditorEvent& event) { return NativeWorkspaceEvent(event); };
    nativeExtension_->detach = [this]
    {
        nativeUi_.Clear();
        nativePanels_.clear();
        nativeContext_ = nullptr;
        nativeViewport_ = nullptr;
    };
    nativeExtension_->overlay = [this](uint32_t id, BKNode* node, BuiRaster* raster, const int* rect)
    { NativeStreamOverlay(id, node, raster, rect); };
    nativeExtension_->viewportEvent = [this](uint32_t id, BKNode* node, const BKCustomEvent& event)
    { return NativeConfirmation() || NativeStreamViewportEvent(id, node, event); };
    nativeExtension_->selectionChanged = [this](std::optional<EntityId> id, int mods)
    {
        if (engine_.IsPlaying() || Busy())
            return;
        Defer(
            [this, id, mods]
            {
                if (streamBoundsHandle_ && id == streamBoundsHandle_)
                    return;
                ClearStreamBoundsHandle();
                if (!id || !previewIds_.contains(*id))
                {
                    selected_.clear();
                    selection_.clear();
                }
                else
                {
                    const auto name = previewIds_.at(*id);
                    if (!(mods & BK_CTRL))
                        selection_.clear();
                    if ((mods & BK_CTRL) && selection_.contains(name))
                        selection_.erase(name);
                    else
                        selection_.insert(name);
                    selected_ = selection_.contains(name) ? name : selection_.empty() ? "" : *selection_.begin();
                }
                RebuildNativeUi();
            });
    };
    nativeExtension_->capturePointerInPlay = true;
    engine_.SetNativeEditorExtension(nativeExtension_);
}
Json NativeLayout() const
{
    Json windows = Json::array();
    for (const auto& [name, state] : nativePanels_)
    {
        int rect[4]{};
        BK_node_rect(name == "Viewport" && state.body ? state.body : state.area, rect);
        const bool tab = !state.tabs || static_cast<int>(BK_get_num(state.tabs, "value")) == state.index;
        windows.push_back({{"name", name},
                           {"dock_id", reinterpret_cast<uintptr_t>(state.area)},
                           {"position", {rect[0], rect[1]}},
                           {"size", {rect[2], rect[3]}},
                           {"active", tab && rect[2] > 0 && rect[3] > 0},
                           {"tab_id", state.index},
                           {"tab_visible", tab}});
    }
    const auto selected = engine_.GetEditorSelection();
    return {{"provider", "bui"},
            {"settings", (queue_ / "layout-project-v3.ini.bui-1.json").string()},
            {"windows", windows},
            {"panels", panels_},
            {"viewport_selection", selected ? Json(*selected) : Json(nullptr)},
            {"menus", {"File", "Edit", "Create", "Window", "View", "Build", "Help"}}};
}
