dl64::NativeUi nativeUi_;
std::shared_ptr<NativeEditorExtension> nativeExtension_;
struct NativePanelState
{
    BKNode* area = nullptr;
    BKNode* body = nullptr;
    std::string panel;
    std::optional<uint32_t> viewport;
    std::optional<EntityId> camera;
};
std::map<std::string, NativePanelState> nativePanels_;
std::map<std::pair<std::string, std::string>, dl64::NativeUi::AreaView> nativePanelViews_;
dl64::NativePanelWorkspace nativeWorkspace_ = dl64::NativePanelWorkspace::Defaults();
dl64::NativePanelWorkspace::Nodes nativeAreaNodes_;
std::unique_ptr<lightengine::native::AreaTree> nativeAreaTree_;
std::map<std::string, lightengine::ViewportConfig> nativeViewportSettings_;
BKContext* nativeContext_ = nullptr;
BKNode* nativeScreen_ = nullptr;
std::string nativeSignature_, nativeBuildingArea_, nativeFocusedArea_ = "inspector", nativeRuntimePanel_;
std::string nativeSavedWorkspace_;
std::string nativeViewportScene_;
bool nativeRebuildRequested_ = true, nativeContinuousAction_ = false;
bool nativeBuiltTransient_ = true, nativeWorkspaceLoaded_ = false, nativeWorkspaceDirty_ = false;

bool NativeConfirmation() const
{
    return showUnsaved_ || showNew_ || showDelete_;
}
bool NativeEditingLayout() const
{
    // Requests and deferred widget actions can arrive between a mode change
    // and the next rebuild. Both the live mode and the built tree must agree.
    return !nativeBuiltTransient_ && !engine_.IsPlaying() && !NativeConfirmation();
}
bool NativePanelAvailable(std::string_view name) const
{
    return NativeEditingLayout() || (engine_.IsPlaying() && !NativeConfirmation() &&
                                     (name == "Play Inspector" || name == "Project Status" || name == "Controls"));
}
void RebuildNativeUi()
{
    nativeRebuildRequested_ = true;
}
BKNode* NativePanel(const std::string& name)
{
    const auto found = nativePanels_.find(nativeBuildingArea_);
    return found == nativePanels_.end() || found->second.panel != name ? nullptr : found->second.body;
}
void CaptureNativePanelView(const std::string& id)
{
    const auto found = nativePanels_.find(id);
    if (found != nativePanels_.end() && !found->second.viewport && found->second.body)
        nativePanelViews_[{id, found->second.panel}].Capture(BK_node_parent(found->second.body));
}
fs::path NativeWorkspacePath() const
{
    return queue_ / "workspace-panels-v3.json";
}
void NativePanelVisibility()
{
    for (auto& [name, visible] : panels_)
        visible = false;
    for (const auto& area : nativeWorkspace_.areas.Areas())
        if (auto found = panels_.find(nativeWorkspace_.Panel(area.id)); found != panels_.end())
            found->second = true;
}
void LoadNativeWorkspace()
{
    if (nativeWorkspaceLoaded_)
        return;
    nativeWorkspaceLoaded_ = true;
    const auto path = NativeWorkspacePath();
    if (fs::exists(path))
    {
        std::ifstream file(path, std::ios::binary);
        std::string text;
        char bytes[4096];
        while (file.read(bytes, sizeof(bytes)) || file.gcount())
        {
            text.append(bytes, static_cast<size_t>(file.gcount()));
            if (text.size() > lightengine::native::AreaWorkspace::MaxSerializedBytes)
                break;
        }
        std::string error;
        if (!nativeWorkspace_.Restore(text, error))
            status_ = "Could not restore panel workspace: " + error;
        else
        {
            nativeSavedWorkspace_ = text;
            const auto document = Json::parse(text);
            if (const auto views = document.find("viewportSettings");
                views != document.end() && views->is_object() && document.contains("scene") &&
                document["scene"].is_string() && document["scene"].get<std::string>() == source_.filename().string())
                for (const auto& area : nativeWorkspace_.areas.Areas())
                    if (const auto row = views->find(area.id); row != views->end() && row->is_object())
                    {
                        auto& settings = nativeViewportSettings_[area.id];
                        if (row->contains("camera") && (*row)["camera"].is_number_unsigned() &&
                            (*row)["camera"].get<uint64_t>() <= std::numeric_limits<EntityId>::max())
                            settings.cameraId = (*row)["camera"].get<EntityId>();
                        if (row->contains("frustum") && (*row)["frustum"].is_boolean())
                            settings.showObservedFrustum = (*row)["frustum"].get<bool>();
                        if (row->contains("lights") && (*row)["lights"].is_boolean())
                            settings.drawLightGizmos = (*row)["lights"].get<bool>();
                    }
        }
    }
    else if (fs::exists(queue_ / "workspace-v2.json"))
    {
        // The old right-side tabs migrate to one ordinary editor area.
        try
        {
            const auto old = ReadJson(queue_ / "workspace-v2.json");
            for (const auto* name : dl64::NativePanelWorkspace::PanelNames)
                if (std::string_view(name) != "Viewport" && std::string_view(name) != "Objects" &&
                    std::string_view(name) != "Inspector" && old.value(name, false))
                {
                    std::string error;
                    nativeWorkspace_.SetPanel("inspector", name, error);
                    break;
                }
        }
        catch (const std::exception& error)
        {
            status_ = error.what();
        }
    }
    NativePanelVisibility();
    nativeViewportScene_ = source_.filename().string();
}
void CaptureNativeWorkspace()
{
    if (nativeBuiltTransient_ || !nativeScreen_)
        return;
    std::string error;
    if (!nativeWorkspace_.Capture(nativeScreen_, nativeAreaNodes_, error))
        throw std::runtime_error("Could not capture panel workspace: " + error);
    nativeWorkspaceDirty_ = true;
}
void SaveNativeWorkspace()
{
    if (!nativeWorkspaceDirty_ || !nativeWorkspace_.HasGraph())
        return;
    auto state = Json::parse(nativeWorkspace_.Serialize());
    state["scene"] = source_.filename().string();
    auto& views = state["viewportSettings"] = Json::object();
    for (const auto& area : nativeWorkspace_.areas.Areas())
        if (const auto found = nativeViewportSettings_.find(area.id); found != nativeViewportSettings_.end())
        {
            const auto& view = found->second;
            views[area.id] = {{"camera", view.cameraId ? Json(*view.cameraId) : Json(nullptr)},
                              {"frustum", view.showObservedFrustum},
                              {"lights", view.drawLightGizmos ? Json(*view.drawLightGizmos) : Json(nullptr)}};
        }
    const auto text = state.dump();
    if (text != nativeSavedWorkspace_)
    {
        AtomicWrite(NativeWorkspacePath(), text);
        nativeSavedWorkspace_ = text;
    }
    nativeWorkspaceDirty_ = false;
}
void SwitchNativePanel(const std::string& id, const std::string& panel)
{
    CaptureNativeWorkspace();
    std::string error;
    if (!nativeWorkspace_.SetPanel(id, panel, error))
        throw std::runtime_error(error);
    nativeFocusedArea_ = id;
    NativePanelVisibility();
    nativeWorkspaceDirty_ = true;
    RebuildNativeUi();
}
void ShowNativePanel(const std::string& name, bool visible = true)
{
    if (!dl64::NativePanelWorkspace::KnownPanel(name))
        throw std::runtime_error("Unknown panel: " + name);
    // Failed background operations can request diagnostics while a temporary
    // layout is visible. Keep the error in status_ without replacing an editor.
    if (!NativePanelAvailable(name))
        return;
    LoadNativeWorkspace();
    if (engine_.IsPlaying())
    {
        if ((nativeRuntimePanel_ == name) == visible)
            return;
        nativeRuntimePanel_ = visible ? name : "";
        RebuildNativeUi();
        return;
    }
    for (const auto& area : nativeWorkspace_.areas.Areas())
        if (nativeWorkspace_.Panel(area.id) == name)
        {
            if (visible)
            {
                nativeFocusedArea_ = area.id;
                return;
            }
        }
    if (!visible)
    {
        std::vector<std::string> ids;
        for (const auto& area : nativeWorkspace_.areas.Areas())
            if (nativeWorkspace_.Panel(area.id) == name)
                ids.push_back(area.id);
        for (const auto& id : ids)
            SwitchNativePanel(id, name == "Inspector" ? "Objects" : "Inspector");
        return;
    }
    auto target = nativeFocusedArea_;
    if (!nativeWorkspace_.areas.Find(target) || nativeWorkspace_.Panel(target) == "Viewport")
    {
        target = nativeWorkspace_.areas.Areas().back().id;
        for (const auto& area : nativeWorkspace_.areas.Areas())
            if (nativeWorkspace_.Panel(area.id) != "Viewport" && nativeWorkspace_.Panel(area.id) != "Objects")
            {
                target = area.id;
                break;
            }
    }
    SwitchNativePanel(target, name);
}
void ResetNativeWorkspace()
{
    if (!NativeEditingLayout())
        throw std::runtime_error("Return to the editing workspace before resetting its layout");
    if (nativeAreaTree_)
        nativeAreaTree_->Deactivate();
    nativeWorkspace_ = dl64::NativePanelWorkspace::Defaults();
    nativeViewportSettings_.clear();
    nativeResourceStates_.clear();
    nativePanelViews_.clear();
    nativeObjectFilters_.clear();
    nativeSavedWorkspace_.clear();
    nativeFocusedArea_ = "inspector";
    nativeRuntimePanel_.clear();
    // Old nodes will be detached next frame; never capture them into the reset model.
    nativeBuiltTransient_ = true;
    NativePanelVisibility();
    RebuildNativeUi();
}
Json NativeAreaCommand(const std::string& op, const Json& args)
{
    if (!NativeEditingLayout() || Busy() || engine_.IsEditorInteractionActive())
        throw std::runtime_error("Finish the current interaction before editing the workspace");
    const auto area = [this](const std::string& id)
    {
        const auto found = nativeAreaNodes_.find(id);
        if (found == nativeAreaNodes_.end())
            throw std::runtime_error("Unknown editor area: " + id);
        return found->second;
    };
    Json result = {{"scheduled", true}};
    if (op == "set_area_editor")
        SwitchNativePanel(args.at("area_id").get<std::string>(), args.at("editor").get<std::string>());
    else if (op == "split_area")
    {
        const auto axis = args.value("axis", std::string("vertical"));
        const auto ratio = args.value("ratio", .5);
        if ((axis != "vertical" && axis != "horizontal") || !std::isfinite(ratio) || ratio <= 0 || ratio >= 1)
            throw std::runtime_error("Split requires vertical/horizontal axis and a ratio between zero and one");
        auto* created = BK_area_split(area(args.at("area_id")), axis == "vertical" ? BK_AXIS_V : BK_AXIS_H,
                                      static_cast<float>(ratio));
        if (!created)
            throw std::runtime_error("This area cannot split at the requested size or workspace capacity");
        result["area_id"] = BK_get_str(created, "key");
    }
    else if (op == "join_areas")
    {
        if (!BK_area_join(area(args.at("keep")), area(args.at("remove"))))
            throw std::runtime_error("The selected areas cannot join");
    }
    else
        throw std::runtime_error("Unknown workspace operation");
    CaptureNativeWorkspace();
    RebuildNativeUi();
    return result;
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
                {"projector", activeProjector_},
                {"revision", history_.Revision()},
                {"entities", document_.contains("entities") ? document_.at("entities").size() : 0},
                {"materials", document_.contains("materials") ? document_.at("materials").size() : 0},
                {"panels", panels_},
                {"playing", engine_.IsPlaying()},
                {"paused", engine_.IsPlayPaused()},
                {"busy", Busy()},
                {"pending", pendingAction_},
                {"dialogs", {showUnsaved_, showNew_, showDelete_}},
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
         {"Guard sight", "", [this] { debugSight_ = !debugSight_; }, true, debugSight_ ? 1 : 0},
         {"Geometry heatmap", "", [this] { TogglePerformanceOverlay("geometry"); },
          ResidentPerformanceAvailable() && !playing, performanceOverlay_ == "geometry" ? 1 : 0},
         {"Light overlap", "", [this] { TogglePerformanceOverlay("lights"); },
          ResidentPerformanceAvailable() && !playing, performanceOverlay_ == "lights" ? 1 : 0},
         {"Restore default workspace", "", [this] { ResetWorkspace(); }, !playing && !NativeConfirmation()}});
    nativeUi_.Menu(header, "Build",
                   {{"Build ROM", "", [this] { Save(true); }, !locked},
                    {dirty_ ? "Save + benchmark level in Ares" : "Benchmark level in Ares", "",
                     [this] { BeginLevelBenchmark(true); }, !locked && ResidentPerformanceAvailable()},
                    {"Run level in Ares", "", [this] { Save(true, {}, "level"); }, !locked},
                    {"Run game menu in Ares", "", [this] { Save(true, {}, "menu"); }, !locked},
                    {"Build diagnostics...", "", [this] { ShowPanel("Build & Diagnostics"); },
                     NativePanelAvailable("Build & Diagnostics")}});
    nativeUi_.Menu(header, "Help",
                   {{"Project status", "", [this] { ShowPanel("Project Status"); }, NativePanelAvailable("Project Status")},
                    {"Controls", "", [this] { ShowPanel("Controls"); }, NativePanelAvailable("Controls")}});
    if (!playing)
        nativeUi_.Button(
            header, "Play",
            [this]
            {
                nativeStart_ = testStart_;
                nativeRequested_ = true;
            },
            [this] { return !Busy() && pendingAction_.empty() && !NativeConfirmation(); });
    else
    {
        nativeUi_.Button(header, engine_.IsPlayPaused() ? "Resume" : "Pause",
                         [this] { engine_.SetPlayPaused(!engine_.IsPlayPaused()); });
        nativeUi_.Button(header, "Step", [this] { engine_.StepPlayMode(); }, [this] { return engine_.IsPlayPaused(); });
        nativeUi_.Button(header, "Restart", [this] { NativeCommand("restart_play", Json::object()); });
        nativeUi_.Button(header, "Stop", [this] { engine_.ExitPlayMode(); });
        if (ResidentPerformanceAvailable())
            nativeUi_.Button(header, "Keep test start + stop", [this] { KeepTestStart(Json::object()); },
                             [this] { return CanKeepTestStart(); });
        nativeUi_.Button(header, nativeRuntimePanel_ == "Play Inspector" ? "Hide inspector" : "Inspect",
                         [this] { ShowPanel("Play Inspector", nativeRuntimePanel_ != "Play Inspector"); });
    }
    nativeUi_.Text(header,
                   [this]
                   {
                       return LevelLabel(document_.value("title", std::string())) + (dirty_ ? " *" : "") +
                              (Busy() ? " | Working..." : "");
                   });
    for (int i = 0; i < BK_node_child_count(header); ++i)
        dl64::NativeUi::ContentSized(BK_node_child(header, i));
}
void ApplyNativeViewportSettings(const std::string& id, lightengine::ViewportState& state)
{
    // Render channels are reused. Only a saved assignment or an explicit
    // split clone should bring camera and overlay settings to another area.
    auto& settings = nativeViewportSettings_[id];
    auto& camera = settings.cameraId;
    const auto& scene = engine_.GetActiveScene();
    if (initialized_ && camera &&
        (*camera >= scene.alive.size() || !scene.alive[*camera] || *camera >= scene.cameras.size() ||
         !scene.cameras[*camera]))
    {
        camera.reset();
        nativeWorkspaceDirty_ = true;
    }
    state.ApplySettings(settings);
}
void BuildNativeArea(const std::string& id, BKNode* area, NativeEditorHost& host, const std::string& panel,
                     std::optional<uint32_t> channel = {})
{
    BK_set_str(area, "key", id.c_str());
    BK_set_str(area, "editor", panel.c_str());
    auto* header = nativeUi_.Node(area, "areaheader");
    nativeUi_.Enabled(header, [this] { return !nativeBuiltTransient_; });
    dl64::NativeUi::Options options;
    for (const auto* name : dl64::NativePanelWorkspace::PanelNames)
        options.emplace_back(name, name);
    auto* selector = nativeUi_.Dropdown(
        header, std::move(options),
        [this, id, panel] { return nativeBuiltTransient_ ? panel : nativeWorkspace_.Panel(id); },
        [this, id](const std::string& selected)
        {
            if (!NativeEditingLayout())
                return;
            try
            {
                SwitchNativePanel(id, selected);
            }
            catch (const std::exception& error)
            {
                // A refused editor switch must not replace this area with diagnostics.
                status_ = error.what();
            }
        });
    dl64::NativeUi::ContentSized(selector);
    nativeUi_.Enabled(selector, [this] { return NativeEditingLayout() && !Busy(); });
    auto& runtime = nativePanels_[id];
    runtime = {area, nullptr, panel, {}, {}};
    if (panel == "Viewport")
    {
        runtime.viewport = host.AddViewport(area, channel.value_or(0), false);
        auto* state = host.GetViewportState(*runtime.viewport);
        if (state)
        {
            if (!nativeBuiltTransient_)
                ApplyNativeViewportSettings(id, *state);
            runtime.camera = state->cameraId;
        }
        auto cameras = dl64::NativeUi::Options{{"active", "Active camera"}};
        const auto& scene = engine_.GetActiveScene();
        for (size_t camera = 0; camera < scene.cameras.size(); ++camera)
            if (camera < scene.alive.size() && scene.alive[camera] && scene.cameras[camera])
                cameras.emplace_back(std::to_string(camera), scene.names[camera]);
        auto* camera = nativeUi_.Dropdown(
            header, std::move(cameras),
            [this, id]
            {
                const auto& settings = nativeViewportSettings_[id];
                return settings.cameraId ? std::to_string(*settings.cameraId) : "active";
            },
            [this, id](const std::string& value)
            {
                nativeViewportSettings_[id].cameraId =
                    value == "active" ? std::nullopt
                                      : std::optional<EntityId>(static_cast<EntityId>(std::stoul(value)));
                nativeWorkspaceDirty_ = true;
            });
        dl64::NativeUi::ContentSized(camera);
        nativeUi_.Enabled(camera, [this] { return !nativeBuiltTransient_; });
        nativeUi_.Toggle(
            header, "Lights", [this, id] { return nativeViewportSettings_[id].drawLightGizmos.value_or(false); },
            [this, id](bool value)
            {
                nativeViewportSettings_[id].drawLightGizmos = value;
                nativeWorkspaceDirty_ = true;
            });
        nativeUi_.Toggle(
            header, "Frustum", [this, id] { return nativeViewportSettings_[id].showObservedFrustum; },
            [this, id](bool value)
            {
                nativeViewportSettings_[id].showObservedFrustum = value;
                nativeWorkspaceDirty_ = true;
            });
        for (int i = 0; i < BK_node_child_count(area); ++i)
            if (auto* node = BK_node_child(area, i); std::string_view(BK_node_type(node)) == "custom")
                runtime.body = node;
        return;
    }
    auto* scroll = nativeUi_.Node(area, "scroll");
    BK_set_num(scroll, "fill", 1);
    runtime.body = nativeUi_.Column(scroll);
    nativeBuildingArea_ = id;
    if (NativeConfirmation())
        BuildNativeLevelDialogs(runtime.body);
    else if (panel == "Streaming")
        BuildNativeStreaming();
    else if (panel == "Renderer resources")
        BuildNativeResources();
    else if (panel == "Build & Diagnostics" || panel == "Project Status" || panel == "Audio Memory" ||
             panel == "Play Inspector" || panel == "Controls")
        BuildNativeDiagnostics();
    else
        BuildNativeAuthoring();
    nativeBuildingArea_.clear();
    if (!nativeBuiltTransient_)
        if (const auto view = nativePanelViews_.find({id, panel}); view != nativePanelViews_.end())
            view->second.Restore(scroll);
}
void BuildNativeWorkspace(NativeEditorHost& host)
{
    LoadNativeWorkspace();
    if (nativeViewportScene_ != source_.filename().string())
    {
        nativePanelViews_.clear();
        for (auto& [id, settings] : nativeViewportSettings_)
            settings.cameraId.reset();
        nativeViewportScene_ = source_.filename().string();
    }
    nativeContext_ = host.context;
    nativeScreen_ = host.screen;
    nativeBuiltTransient_ = engine_.IsPlaying() || NativeConfirmation();
    if (!engine_.IsPlaying())
        nativeRuntimePanel_.clear();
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
    nativeDiagnosticSnapshots_.clear();
    nativeDiagnosticFrame_ = frame_;
    if (nativeBuiltTransient_)
    {
        auto* viewArea = nativeUi_.Node(host.screen, "area");
        const auto sidePanel = NativeConfirmation() ? "Levels" : nativeRuntimePanel_;
        if (!sidePanel.empty())
        {
            auto* side = BK_area_split(viewArea, BK_AXIS_V, .70f);
            BuildNativeArea("runtime/tool", side, host, sidePanel);
        }
        BuildNativeArea("runtime/viewport", viewArea, host, "Viewport", 0);
        BK_set_str(host.screen, "ops", "resize");
    }
    else
    {
        std::string error;
        if (nativeWorkspace_.HasGraph())
        {
            if (!nativeWorkspace_.RestoreScreen(host.screen, nativeAreaNodes_, error))
                throw std::runtime_error(error);
        }
        else
        {
            auto* center = nativeUi_.Node(host.screen, "area");
            auto* left = BK_area_split(center, BK_AXIS_V, .18f);
            auto* right = BK_area_split(center, BK_AXIS_V, .66f);
            nativeAreaNodes_ = {{"objects", left}, {"viewport", center}, {"inspector", right}};
        }
        for (const auto& area : nativeWorkspace_.areas.Areas())
            BuildNativeArea(area.id, nativeAreaNodes_.at(area.id), host, nativeWorkspace_.Panel(area.id),
                            area.viewportId);
        lightengine::native::AreaTree::Callbacks callbacks;
        callbacks.clone = [this](const std::string& id, const std::string& source)
        {
            std::string error;
            if (!nativeWorkspace_.ClonePanel(id, source, error))
                throw std::runtime_error(error);
            CloneNativeResourceState(id, source);
            CloneNativeObjectState(id, source);
            CaptureNativePanelView(source);
            const auto panel = nativeWorkspace_.Panel(id);
            if (const auto view = nativePanelViews_.find({source, panel}); view != nativePanelViews_.end())
                nativePanelViews_[{id, panel}] = view->second;
            nativeViewportSettings_.erase(id);
            if (const auto view = nativeViewportSettings_.find(source); view != nativeViewportSettings_.end())
                nativeViewportSettings_[id] = view->second;
        };
        callbacks.close = [this](const std::string& id)
        {
            // A partial join can clone an area after its nodes are retired.
            CaptureNativePanelView(id);
            nativeUi_.ForgetSubtree(nativeAreaNodes_.at(id));
            nativePanels_.erase(id);
            nativeWorkspace_.RetirePanel(id);
        };
        callbacks.build = [this](const lightengine::native::EditorArea&, BKNode*) { RebuildNativeUi(); };
        callbacks.changed = [this]
        {
            nativeWorkspace_.Settle();
            SettleNativeResourceStates();
            SettleNativeObjectStates();
            std::erase_if(nativePanelViews_,
                          [this](const auto& item) { return !nativeWorkspace_.areas.Find(item.first.first); });
            std::erase_if(nativeViewportSettings_,
                          [this](const auto& item) { return !nativeWorkspace_.areas.Find(item.first); });
            CaptureNativeWorkspace();
            NativePanelVisibility();
            RebuildNativeUi();
        };
        callbacks.error = [this](const std::string& error) { status_ = error; };
        nativeAreaTree_ = std::make_unique<lightengine::native::AreaTree>(nativeWorkspace_.areas, nativeAreaNodes_,
                                                                          std::move(callbacks));
        nativeAreaTree_->Attach(host.screen);
        CaptureNativeWorkspace();
    }
    // The first Project Status area queues a refresh on opening. Rebuilding
    // a still-visible area must not launch another collection.
    projectStatusVisible_ = std::any_of(nativePanels_.begin(), nativePanels_.end(),
                                        [](const auto& item) { return item.second.panel == "Project Status"; });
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
        if (selected || !selected_.empty()) projectorHandle_.reset();
        else if (projectorHandle_) selected = projectorHandle_;
        engine_.SetEditorSelection(Busy() ? std::nullopt : streamBoundsHandle_ ? streamBoundsHandle_ : selected);
    }
    for (auto& [id, area] : nativePanels_)
        if (area.viewport)
        {
            if (auto* state = host.GetViewportState(*area.viewport))
            {
                if (!nativeBuiltTransient_)
                    ApplyNativeViewportSettings(id, *state);
                area.camera = state->cameraId;
            }
        }
    if (!host.interaction.Active())
        try
        {
            SaveNativeWorkspace();
        }
        catch (const std::exception& error)
        {
            status_ = error.what();
        }
    nativeUi_.Sync();
}
bool NativeWorkspaceEvent(const NativeEditorEvent& event)
{
    if (nativeAreaTree_ && nativeAreaTree_->Active() &&
        nativeAreaTree_->HandleEvent(event.node, event.kind, event.a, event.b))
        return true;
    // Remember the area that received input, including its descendants, so
    // commands such as Help > Controls replace that editor instead of opening tabs.
    for (auto* node = event.node; node; node = BK_node_parent(node))
        if (std::string_view(BK_node_type(node)) == "area")
        {
            nativeFocusedArea_ = BK_get_str(node, "key");
            break;
        }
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
    nativeExtension_->ownsWorkspaceLayout = true;
    nativeExtension_->build = [this](NativeEditorHost& host) { BuildNativeWorkspace(host); };
    nativeExtension_->update = [this](NativeEditorHost& host) { FinishNativeWorkspace(host); };
    nativeExtension_->event = [this](const NativeEditorEvent& event) { return NativeWorkspaceEvent(event); };
    nativeExtension_->detach = [this]
    {
        try
        {
            CaptureNativeWorkspace();
            SaveNativeWorkspace();
        }
        catch (const std::exception& error)
        {
            status_ = error.what();
        }
        nativeAreaTree_.reset();
        if (!nativeBuiltTransient_)
            for (const auto& [id, _] : nativePanels_)
                CaptureNativePanelView(id);
        nativeUi_.Clear();
        nativePanels_.clear();
        nativeStreamHits_.clear();
        nativeAreaNodes_.clear();
        nativeContext_ = nullptr;
        nativeScreen_ = nullptr;
    };
    nativeExtension_->overlay = [this](uint32_t id, BKNode* node, BuiRaster* raster, const int* rect)
    { NativePerformanceOverlay(id, raster, rect); NativeStreamOverlay(id, node, raster, rect); };
    nativeExtension_->viewportEvent = [this](uint32_t id, BKNode* node, const BKCustomEvent& event)
    { return NativeConfirmation() || NativeStreamViewportEvent(id, node, event); };
    nativeExtension_->selectionChanged = [this](std::optional<EntityId> id, int mods)
    {
        if (engine_.IsPlaying() || Busy())
            return;
        Defer(
            [this, id, mods]
            {
                if ((streamBoundsHandle_ && id == streamBoundsHandle_) || (projectorHandle_ && id == projectorHandle_))
                    return;
                projectorHandle_.reset();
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
std::optional<EntityId> NativeViewportCamera(uint32_t viewport)
{
    const auto& scene = engine_.GetActiveScene();
    auto camera = scene.cameraId;
    for (const auto& [id, area] : nativePanels_)
        if (area.viewport == viewport)
        {
            camera = area.camera ? area.camera : scene.cameraId;
            break;
        }
    if (!camera || *camera >= scene.alive.size() || !scene.alive[*camera] || *camera >= scene.cameras.size() ||
        !scene.cameras[*camera])
        return std::nullopt;
    return camera;
}
Json NativeLayout() const
{
    Json windows = Json::array();
    for (const auto& [id, state] : nativePanels_)
    {
        int rect[4]{};
        BK_node_rect(state.viewport && state.body ? state.body : state.area, rect);
        windows.push_back({{"name", state.panel},
                           {"area_id", id},
                           {"editor", state.panel},
                           {"viewport_id", state.viewport ? Json(*state.viewport) : Json(nullptr)},
                           {"dock_id", reinterpret_cast<uintptr_t>(state.area)},
                           {"position", {rect[0], rect[1]}},
                           {"size", {rect[2], rect[3]}},
                           {"active", rect[2] > 0 && rect[3] > 0},
                           {"tab_id", 0},
                           {"tab_visible", true}});
    }
    const auto selected = engine_.GetEditorSelection();
    return {{"provider", "bui"},
            {"settings", NativeWorkspacePath().string()},
            {"windows", windows},
            {"panels", panels_},
            {"panel_types", dl64::NativePanelWorkspace::PanelNames},
            {"viewport_selection", selected ? Json(*selected) : Json(nullptr)},
            {"menus", {"File", "Edit", "Create", "View", "Build", "Help"}}};
}
