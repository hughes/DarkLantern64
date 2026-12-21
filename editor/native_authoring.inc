// Retained native authoring controls. Capture source IDs, never references
// into the document: deferred commands may replace or grow its arrays.
template <size_t N> static void NativeAuthorBuffer(char (&buffer)[N], const std::string& value)
{
    const auto count = std::min(value.size(), N - 1);
    std::copy_n(value.data(), count, buffer);
    buffer[count] = '\0';
}

bool NativeAuthorEditable() const
{
    return !Busy() && !engine_.IsPlaying();
}

Json NativeAuthorEntity(const std::string& id)
{
    const auto* entity = Entity(id);
    return entity ? *entity : Json::object();
}

static std::array<double, 3> NativeAuthorVector(const Json& value)
{
    std::array<double, 3> result{};
    if (value.is_array())
        for (size_t axis = 0; axis < std::min<size_t>(3, value.size()); ++axis)
            if (value[axis].is_number())
                result[axis] = value[axis].get<double>();
    return result;
}

static std::array<float, 4> NativeAuthorColor(const Json& value)
{
    std::array<float, 4> result{0, 0, 0, 1};
    if (value.is_array())
        for (size_t channel = 0; channel < std::min<size_t>(4, value.size()); ++channel)
            if (value[channel].is_number())
                result[channel] = value[channel].get<float>();
    return result;
}

void NativeAuthorRgb(BKNode* parent, const std::string& label, std::function<std::array<float, 4>()> get,
                     std::function<void(std::array<float, 4>)> set)
{
    auto* body = nativeUi_.Section(parent, label);
    for (int channel = 0; channel < 3; ++channel)
        nativeUi_.Number(
            body, std::array{"Red", "Green", "Blue"}[channel], [get, channel] { return get()[channel]; },
            [get, set, channel](double value)
            {
                auto color = get();
                color[channel] = static_cast<float>(value);
                set(color);
            },
            0, 1, .01);
}

Json NativeAuthorMaterial(const std::string& id)
{
    if (auto* local = Material(id)) return *local;
    if (report_.contains("resolved_catalog"))
        for (const auto& material : report_.at("resolved_catalog").at("materials"))
            if (material.at("id") == id) return material;
    return Json::object();
}

void NativeAuthorSelect(const std::string& id, bool add = false)
{
    if (!Entity(id))
        return;
    ClearStreamBoundsHandle();
    if (!add)
        selection_.clear();
    selection_.insert(id);
    selected_ = id;
}

void BuildNativeLevels(BKNode* parent)
{
    auto* body = nativeUi_.Column(parent);
    nativeUi_.Enabled(body, [this] { return NativeAuthorEditable() && pendingAction_.empty(); });
    nativeUi_.Button(body, "Refresh level catalog", [this] { RefreshLevels(); });
    std::vector<std::pair<std::string, std::string>> levels;
    if (catalog_.contains("levels"))
        for (const auto& level : catalog_.at("levels"))
        {
            const std::string file = level.at("file");
            levels.emplace_back(file, LevelLabel(level.at("title")) + " (" + file + ")");
        }
    nativeUi_.Choice(
        body, "Project level", levels, [this] { return browserLevel_; },
        [this](const std::string& file) { browserLevel_ = file; });
    auto* actions = nativeUi_.Row(body);
    nativeUi_.Button(
        actions, "Open", [this] { QueueAction({{"op", "open"}, {"file", browserLevel_}}); },
        [this] { return LevelEntry(browserLevel_) != nullptr; });
    nativeUi_.Button(actions, "New level",
                     [this]
                     {
                         newDuplicate_ = false;
                         showNew_ = true;
                     });
    nativeUi_.Button(
        actions, "Duplicate",
        [this]
        {
            newDuplicate_ = true;
            showNew_ = true;
        },
        [this] { return LevelEntry(browserLevel_) != nullptr; });
    nativeUi_.Button(
        actions, "Delete", [this] { showDelete_ = true; }, [this] { return LevelEntry(browserLevel_) != nullptr; });
    auto* settings = nativeUi_.Column(body);
    nativeUi_.Enabled(settings, [this] { return LevelEntry(browserLevel_) != nullptr; });
    nativeUi_.Toggle(
        settings, "Include in game menu",
        [this]
        {
            const auto* level = LevelEntry(browserLevel_);
            return level && level->value("in_bundle", false);
        },
        [this](bool included) { QueueAction({{"op", "update"}, {"file", browserLevel_}, {"in_bundle", included}}); });
    nativeUi_.Text(body, [this] { return "Editing: " + source_.filename().string() + (dirty_ ? " *" : ""); });
    nativeUi_.Entry(
        body, "Level title", [this] { return document_.value("title", std::string()); },
        [this](const std::string& title)
        {
            ObserveDocument();
            document_["title"] = title;
            dirty_ = true;
        },
        80);
    nativeUi_.Label(body, "Save + Cook applies the draft title and validates the level.");
}

void BuildNativeLevelDialogs(BKNode* parent)
{
    if (!parent)
        return;
    if (showNew_)
    {
        auto* create = nativeUi_.Section(parent, "Create level");
        nativeUi_.Enabled(create, [this] { return !Busy(); });
        nativeUi_.Text(create,
                       [this]
                       {
                           return newDuplicate_ ? "Duplicate the selected saved level: " + browserLevel_
                                                : "Start with a small playable room.";
                       });
        nativeUi_.Entry(
            create, "Source name", [this] { return std::string(newName_); },
            [this](const std::string& value) { NativeAuthorBuffer(newName_, value); }, 64);
        nativeUi_.Entry(
            create, "Title", [this] { return std::string(newTitle_); },
            [this](const std::string& value) { NativeAuthorBuffer(newTitle_, value); }, 80);
        nativeUi_.Toggle(
            create, "Include in game menu", [this] { return newInBundle_; },
            [this](bool value) { newInBundle_ = value; });
        auto* createActions = nativeUi_.Row(create);
        nativeUi_.Button(
            createActions, "Create",
            [this]
            {
                Json action{{"op", newDuplicate_ ? "duplicate" : "create"},
                            {"name", newName_},
                            {"title", newTitle_},
                            {"in_bundle", newInBundle_}};
                if (newDuplicate_)
                    action["file"] = browserLevel_;
                QueueAction(action);
                showNew_ = false;
            },
            [this] { return pendingAction_.empty(); });
        nativeUi_.Button(createActions, "Cancel", [this] { showNew_ = false; });
    }

    if (showDelete_)
    {
        auto* remove = nativeUi_.Section(parent, "Delete level?");
        nativeUi_.Enabled(remove, [this] { return !Busy(); });
        nativeUi_.Text(remove, [this] { return "Delete " + browserLevel_ + "?"; });
        nativeUi_.Label(remove, "Remove this level from the project and game menu. A recoverable copy goes to "
                                ".dev/editor/deleted-levels. Shared models and textures are kept.");
        auto* deleteActions = nativeUi_.Row(remove);
        nativeUi_.Button(
            deleteActions, "Delete level",
            [this]
            {
                QueueAction({{"op", "delete"}, {"file", browserLevel_}});
                showDelete_ = false;
            },
            [this] { return pendingAction_.empty() && LevelEntry(browserLevel_); });
        nativeUi_.Button(deleteActions, "Cancel", [this] { showDelete_ = false; });
    }

    if (showUnsaved_)
    {
        auto* unsaved = nativeUi_.Section(parent, "Unsaved changes");
        nativeUi_.Enabled(unsaved, [this] { return !Busy(); });
        nativeUi_.Text(unsaved,
                       [this] { return "Save changes to " + source_.filename().string() + " before continuing?"; });
        auto* audioWarning =
            nativeUi_.Text(unsaved, [] { return "Audio planning changes will also be applied or discarded."; });
        nativeUi_.Visible(audioWarning, [this] { return audioDraft_ != audioConfig_; });
        nativeUi_.Button(unsaved, "Save and continue",
                         [this]
                         {
                             if (audioDraft_ != audioConfig_)
                                 RecalculateAudio(audioDraft_, true);
                             Save(false);
                             continueAfterSave_ = true;
                             showUnsaved_ = false;
                         });
        nativeUi_.Button(unsaved, "Discard and continue",
                         [this]
                         {
                             pendingAction_["discard"] = true;
                             actionReady_ = true;
                             showUnsaved_ = false;
                         });
        nativeUi_.Button(unsaved, "Cancel",
                         [this]
                         {
                             pendingAction_ = Json::object();
                             actionRequestId_.clear();
                             showUnsaved_ = false;
                         });
    }
    nativeUi_.Text(parent, [this] { return status_; });
}

std::map<std::string, std::shared_ptr<std::string>> nativeObjectFilters_;
void CloneNativeObjectState(const std::string& id, const std::string& source)
{
    if (const auto found = nativeObjectFilters_.find(source); found != nativeObjectFilters_.end())
        nativeObjectFilters_[id] = std::make_shared<std::string>(*found->second);
}
void SettleNativeObjectStates()
{
    std::erase_if(nativeObjectFilters_, [this](const auto& item) { return !nativeWorkspace_.areas.Find(item.first); });
}
void BuildNativeObjects(BKNode* parent)
{
    auto& stored = nativeObjectFilters_[nativeBuildingArea_];
    if (!stored)
        stored = std::make_shared<std::string>();
    const auto filter = stored;
    nativeUi_.Entry(
        parent, "Search objects", [filter] { return *filter; },
        [filter](const std::string& value) { *filter = value; }, 95);
    nativeUi_.Text(parent,
                   [this]
                   {
                       return std::to_string(document_.at("entities").size()) + " objects | " +
                              std::to_string(selection_.size()) + " selected";
                   });
    auto* add = nativeUi_.Section(parent, "Add objects", false);
    nativeUi_.Enabled(add, [this] { return NativeAuthorEditable(); });
    std::vector<std::pair<std::string, std::string>> types;
    for (const auto& type : EnemyTypes())
        types.emplace_back(type.at("id"), type.at("label"));
    nativeUi_.Choice(
        add, "Enemy type", types, [this] { return newEnemyType_; },
        [this](const std::string& value) { newEnemyType_ = value; });
    auto* addActions = nativeUi_.Row(add);
    nativeUi_.Button(addActions, "Add enemy", [this] { AddEnemy({{"enemy_type", newEnemyType_}}); });
    nativeUi_.Button(addActions, "Add waypoint", [this] { AddWaypoint(Json::object()); });
    for (const auto& source : document_.at("entities"))
    {
        const std::string id = source.at("id"), kind = source.at("kind");
        auto* row = nativeUi_.Row(parent);
        nativeUi_.Visible(row,
                          [filter, id, kind]
                          {
                              return filter->empty() || id.find(*filter) != std::string::npos ||
                                     kind.find(*filter) != std::string::npos;
                          });
        nativeUi_.Toggle(
            row, "+", [this, id] { return selection_.empty() ? selected_ == id : selection_.contains(id); },
            [this, id](bool included)
            {
                ClearStreamBoundsHandle();
                if (included)
                {
                    selection_.insert(id);
                    selected_ = id;
                }
                else
                {
                    selection_.erase(id);
                    if (selected_ == id)
                        selected_ = selection_.empty() ? "" : *selection_.begin();
                }
            });
        nativeUi_.Button(row, id + " (" + kind + ")", [this, id] { NativeAuthorSelect(id); });
        auto* warning = nativeUi_.Text(parent,
                                       [this, id]
                                       {
                                           const auto home = ObjectRegionHome(id);
                                           return "  " + id +
                                                  ((home.empty() || home == "MULTIPLE HOMES") ? " [HOME REQUIRED]"
                                                                                              : " [" + home + "]");
                                       });
        nativeUi_.Visible(warning,
                          [this, filter, id, kind]
                          {
                              return !streamDraft_.is_null() &&
                                     (filter->empty() || id.find(*filter) != std::string::npos ||
                                      kind.find(*filter) != std::string::npos);
                          });
    }
}

void NativeAuthorRouteEdit(const std::string& id, size_t index, int direction)
{
    Json route = NativeAuthorEntity(id).value("patrol", Json::array());
    if (index >= route.size())
        throw std::runtime_error("Patrol route changed; select the enemy again");
    if (direction < 0 && index > 0)
        std::swap(route[index], route[index - 1]);
    else if (direction > 0 && index + 1 < route.size())
        std::swap(route[index], route[index + 1]);
    else if (!direction)
        route.erase(route.begin() + index);
    else
        return;
    Json patch{{"patrol", route}};
    if (route.size() < 2)
        patch["behavior"] = "sentry";
    SetEntity({{"id", id}, {"patch", patch}});
    if (route.size() < 2)
        status_ = "Route has fewer than two points; enemy changed to Sentry so the level remains valid.";
}

void BuildNativeEnemy(BKNode* parent, const std::string& id)
{
    std::vector<std::pair<std::string, std::string>> types;
    for (const auto& type : EnemyTypes())
        types.emplace_back(type.at("id"), type.at("label"));
    nativeUi_.Choice(
        parent, "Enemy type", types,
        [this, id] { return NativeAuthorEntity(id).value("enemy_type", std::string("watchman")); },
        [this, id](const std::string& value) { SetEntity({{"id", id}, {"patch", {{"enemy_type", value}}}}); });
    std::vector<std::pair<std::string, std::string>> behaviors{{"sentry", "Sentry (hold / return to post)"}};
    if (NativeAuthorEntity(id).value("patrol", Json::array()).size() >= 2)
        behaviors.emplace_back("patrol", "Patrol (loop route)");
    nativeUi_.Choice(
        parent, "Behavior", behaviors,
        [this, id] { return NativeAuthorEntity(id).value("behavior", std::string("sentry")); },
        [this, id](const std::string& value) { SetEntity({{"id", id}, {"patch", {{"behavior", value}}}}); });
    for (const std::string key : {"speed", "sight_range", "hearing_range"})
    {
        const bool speed = key == "speed";
        nativeUi_.Number(
            parent, key,
            [this, id, key]
            {
                const auto entity = NativeAuthorEntity(id);
                return entity.contains(key)
                           ? entity.at(key).get<double>()
                           : EnemyType(entity.value("enemy_type", std::string("watchman"))).at(key).get<double>();
            },
            [this, id, key](double value) { SetEntity({{"id", id}, {"patch", {{key, value}}}}); }, speed ? .05 : .1,
            speed ? 4 : 128, .02, 2);
        nativeUi_.Button(
            parent, "Use type default: " + key,
            [this, id, key] { SetEntity({{"id", id}, {"patch", {{key, nullptr}}}}); },
            [this, id, key] { return NativeAuthorEntity(id).contains(key); });
    }
    nativeUi_.Text(parent,
                   [this, id]
                   {
                       const auto entity = NativeAuthorEntity(id);
                       if (entity.empty())
                           return std::string();
                       const auto type = EnemyType(entity.value("enemy_type", std::string("watchman")));
                       if (!type.contains("visual_prefab"))
                           return std::string("No shared type visual.");
                       const auto visual = EnemyPrefab(type.at("id"));
                       const std::string prefab = visual.at("id");
                       return "Type visual: " + prefab +
                              (UsesTypeVisual(entity) ? " (using shared default)" : " (explicit instance visual)") +
                              "; resource: " + DefinitionOrigin(prefab);
                   });
    auto* routeBody = nativeUi_.Section(parent, "Patrol route");
    nativeUi_.Text(routeBody,
                   [this, id]
                   {
                       return std::to_string(NativeAuthorEntity(id).value("patrol", Json::array()).size()) +
                              " / 32 route points";
                   });
    const auto route = NativeAuthorEntity(id).value("patrol", Json::array());
    for (size_t index = 0; index < route.size(); ++index)
    {
        const std::string point = route[index];
        auto* row = nativeUi_.Row(routeBody);
        nativeUi_.Button(row, std::to_string(index + 1) + ". " + point,
                         [this, point]
                         {
                             NativeAuthorSelect(point);
                             ShowPanel("Inspector");
                         });
        nativeUi_.Button(
            row, "Up", [this, id, index] { NativeAuthorRouteEdit(id, index, -1); }, [index] { return index > 0; });
        nativeUi_.Button(
            row, "Down", [this, id, index] { NativeAuthorRouteEdit(id, index, 1); },
            [this, id, index] { return index + 1 < NativeAuthorEntity(id).value("patrol", Json::array()).size(); });
        nativeUi_.Button(row, "Remove", [this, id, index] { NativeAuthorRouteEdit(id, index, 0); });
    }
    auto* append = nativeUi_.Column(routeBody);
    nativeUi_.Enabled(append, [this, id] { return NativeAuthorEntity(id).value("patrol", Json::array()).size() < 32; });
    std::vector<std::pair<std::string, std::string>> points{{"", "Choose waypoint..."}};
    for (const auto& entity : document_.at("entities"))
        if (entity.at("kind") == "waypoint")
            points.emplace_back(entity.at("id"), entity.at("id"));
    nativeUi_.Choice(
        append, "Append existing waypoint", points, [] { return std::string(); },
        [this, id](const std::string& point)
        {
            if (point.empty())
                return;
            auto current = NativeAuthorEntity(id).value("patrol", Json::array());
            current.push_back(point);
            SetEntity({{"id", id}, {"patch", {{"patrol", current}}}});
        });
    nativeUi_.Button(append, "Create + append waypoint",
                     [this, id]
                     {
                         const auto enemy = NativeAuthorEntity(id);
                         auto current = enemy.value("patrol", Json::array());
                         Json position = enemy.at("transform").at("position");
                         if (!current.empty())
                             if (const auto* point = Entity(current.back().get<std::string>()))
                                 position = point->at("transform").at("position");
                         const auto result = AddWaypoint({{"position", position}});
                         current.push_back(result.at("entity").at("id"));
                         SetEntity({{"id", id}, {"patch", {{"patrol", current}}}});
                     });
    nativeUi_.Label(routeBody, "Select a route point to edit XYZ. Save + Cook adds its viewport marker. Routes "
                               "follow straight segments in order, then loop; keep them clear of walls.");
    nativeUi_.Label(routeBody, "Waypoints may be shared by routes. Moving one affects all users. Removing a route "
                               "entry keeps its waypoint; deleting a point still in use is refused.");
    nativeUi_.Button(parent, "Duplicate enemy and route", [this, id] { DuplicateEnemy({{"id", id}}); });
    nativeUi_.Button(parent, "Delete enemy", [this, id] { DeleteEntity({{"id", id}}); });
}

void BuildNativeInteractions(BKNode* parent, const std::string& id)
{
    const auto entity = NativeAuthorEntity(id);
    const std::string kind = entity.value("kind", std::string());
    if (kind == "spawn" || kind == "waypoint" || kind == "light")
        return;
    auto* body = nativeUi_.Section(parent, "Interaction & collision");
    if (kind == "control")
    {
        nativeUi_.Label(body, "Linked doors");
        for (const auto& row : document_.at("entities"))
            if (row.at("kind") == "door")
            {
                const std::string door = row.at("id");
                nativeUi_.Toggle(
                    body, door,
                    [this, id, door]
                    {
                        const auto control = NativeAuthorEntity(id);
                        const auto refs =
                            control.value("targets", control.contains("target") ? Json::array({control.at("target")})
                                                                                : Json::array());
                        return std::find(refs.begin(), refs.end(), Json(door)) != refs.end();
                    },
                    [this, id, door](bool linked)
                    {
                        const auto control = NativeAuthorEntity(id);
                        auto refs =
                            control.value("targets", control.contains("target") ? Json::array({control.at("target")})
                                                                                : Json::array());
                        refs.erase(std::remove(refs.begin(), refs.end(), Json(door)), refs.end());
                        if (linked)
                            refs.push_back(door);
                        AuthorCommand("set_game_object", {{"id", id}, {"patch", {{"targets", refs}}}});
                    });
            }
    }
    if (kind == "loot" || kind == "objective")
    {
        const std::string key = kind == "loot" ? "value" : "required_loot";
        nativeUi_.Number(
            body, kind == "loot" ? "Loot value" : "Required loot",
            [this, id, key, kind] { return NativeAuthorEntity(id).value(key, kind == "loot" ? 1.0 : 0.0); },
            [this, id, key](double value)
            {
                AuthorCommand("set_game_object", {{"id", id}, {"patch", {{key, static_cast<int>(std::round(value))}}}});
            },
            0, 1000000, 1, 0);
        if (kind == "objective")
            nativeUi_.Toggle(
                body, "Complete on entering zone", [this, id] { return NativeAuthorEntity(id).value("zone", false); },
                [this, id](bool value)
                { AuthorCommand("set_game_object", {{"id", id}, {"patch", {{"zone", value}}}}); });
        nativeUi_.Number(
            body, "Interaction / zone radius",
            [this, id] { return NativeAuthorEntity(id).value("interaction_radius", 1.5); }, [this, id](double value)
            { AuthorCommand("set_game_object", {{"id", id}, {"patch", {{"interaction_radius", value}}}}); }, .05, 128,
            .05);
    }
    if ((kind == "static" || kind == "loot") && entity.contains("model") && !entity.contains("floor"))
        nativeUi_.Button(body, kind == "loot" ? "Make decorative" : "Make collectible",
                         [this, id, kind]
                         {
                             AuthorCommand("set_game_object",
                                           {{"id", id}, {"patch", {{"kind", kind == "loot" ? "static" : "loot"}}}});
                         });
    if (entity.contains("collider"))
        for (const std::string key : {"center", "half_size"})
            nativeUi_.Vec3(
                body, "Collider " + key,
                [this, id, key]
                {
                    return NativeAuthorVector(
                        NativeAuthorEntity(id).value("collider", Json::object()).value(key, Json::array()));
                },
                [this, id, key](std::array<double, 3> value)
                {
                    auto collider = NativeAuthorEntity(id).at("collider");
                    collider[key] = value;
                    AuthorCommand("set_game_object", {{"id", id}, {"patch", {{"collider", collider}}}});
                },
                .02);
    for (const std::string key : {"model", "material"})
        if (entity.contains(key))
        {
            std::vector<std::pair<std::string, std::string>> options;
            for (const auto& definition : ResolvedDefinitions(key == "model" ? "assets" : "materials"))
                options.emplace_back(definition.at("id"), definition.at("id"));
            nativeUi_.Choice(
                body, key, options, [this, id, key] { return NativeAuthorEntity(id).value(key, std::string()); },
                [this, id, key](const std::string& value)
                { AuthorCommand("set_game_object", {{"id", id}, {"patch", {{key, value}}}}); });
        }
}

void BuildNativeFloor(BKNode* parent, const std::string& id)
{
    const auto entity = NativeAuthorEntity(id);
    if (!entity.contains("floor"))
        return;
    const auto source = entity.at("floor").at("vertices");
    auto [iterator, inserted] = floorVertexInputs_.try_emplace(id);
    auto& input = iterator->second;
    if (inserted || input.source != source)
    {
        input = FloorVertexInput{};
        input.source = source;
        for (int vertex = 0; vertex < 3; ++vertex)
            for (int axis = 0; axis < 3; ++axis)
                input.points[vertex][axis] = source[vertex][axis];
    }
    auto* body = nativeUi_.Section(parent, "Floor triangle");
    nativeUi_.Label(body, "Local XYZ vertices. Collision follows the transformed triangle and its slope. Collision "
                          "debug displays its edges.");
    for (int vertex = 0; vertex < 3; ++vertex)
        nativeUi_.Vec3(
            body, "Vertex " + std::to_string(vertex + 1),
            [this, id, vertex]
            {
                const auto found = floorVertexInputs_.find(id);
                if (found == floorVertexInputs_.end())
                    return std::array<double, 3>{};
                const auto* point = found->second.points[vertex];
                return std::array<double, 3>{point[0], point[1], point[2]};
            },
            [this, id, vertex](std::array<double, 3> value)
            {
                auto& current = floorVertexInputs_.at(id);
                for (int axis = 0; axis < 3; ++axis)
                    current.points[vertex][axis] = static_cast<float>(value[axis]);
                current.pending = true;
            },
            .02);
    nativeUi_.Button(
        body, "Apply floor vertices",
        [this, id]
        {
            Json vertices = Json::array();
            for (const auto& point : floorVertexInputs_.at(id).points)
                vertices.push_back({point[0], point[1], point[2]});
            AuthorCommand("set_game_object", {{"id", id}, {"patch", {{"floor", {{"vertices", vertices}}}}}});
            floorVertexInputs_.at(id).pending = false;
        },
        [this, id] { return floorVertexInputs_.contains(id) && floorVertexInputs_.at(id).pending; });
    auto* pending = nativeUi_.Label(body, "Apply the vertices before saving or validating.");
    nativeUi_.Visible(pending,
                      [this, id] { return floorVertexInputs_.contains(id) && floorVertexInputs_.at(id).pending; });
}

void SelectMaterialImage(const std::string& id)
{
    const auto base=fs::canonical(root_/"content");
    std::vector<wchar_t> file(32768);
    OPENFILENAMEW dialog{};
    dialog.lStructSize=sizeof dialog;
    dialog.hwndOwner=GetActiveWindow();
    dialog.lpstrFile=file.data();
    dialog.nMaxFile=static_cast<DWORD>(file.size());
    dialog.lpstrFilter=L"PNG or JPEG\0*.png;*.jpg;*.jpeg\0";
    dialog.lpstrTitle=L"Choose a texture inside the project content folder";
    dialog.lpstrInitialDir=base.c_str();
    dialog.Flags=OFN_FILEMUSTEXIST|OFN_PATHMUSTEXIST|OFN_NOCHANGEDIR|OFN_EXPLORER;
    if (!GetOpenFileNameW(&dialog))
    {
        if (CommDlgExtendedError()) throw std::runtime_error("Could not open the image picker.");
        return;
    }
    const auto path=fs::canonical(file.data());
    auto relative=path.lexically_relative(base);
    if (relative.empty() || relative.is_absolute() || *relative.begin()=="..")
        throw std::runtime_error("Put the image in this project's content folder before selecting it.");
    auto ext=relative.extension().string();
    std::transform(ext.begin(),ext.end(),ext.begin(),[](unsigned char ch){return char(std::tolower(ch));});
    int w=0,h=0,channels=0;
    if ((ext!=".png" && ext!=".jpg" && ext!=".jpeg") || fs::file_size(path)>16*1024*1024 ||
        !stbi_info(path.string().c_str(),&w,&h,&channels) || int64_t(w)*h>16*1024*1024)
        throw std::runtime_error("Choose a readable PNG or JPEG within 16 MiB and 16 megapixels.");
    auto texture=NativeAuthorMaterial(id).value("texture",Json{{"width",32},{"height",32},{"format","RGBA16"}});
    texture["uri"]=relative.generic_string();
    SetMaterial({{"id",id},{"patch",{{"texture",texture}}}});
}

void BuildNativeMaterial(BKNode* parent, const std::string& id, const std::string& object)
{
    const auto material = NativeAuthorMaterial(id);
    if (material.empty())
        return;
    auto* body = nativeUi_.Section(parent, "Material", false);
    const auto origin = DefinitionOrigin(id);
    nativeUi_.Label(body, id + (origin.empty() ? " (level material)" : " (linked shared material)"));
    std::vector<std::pair<std::string, std::string>> choices;
    const bool hasUVs = HasMaterialUVs(NativeAuthorEntity(object));
    if (!hasUVs) nativeUi_.Label(body, "Mesh has no complete UVs. Showing untextured materials.");
    for (const auto& entry : ResolvedDefinitions("materials"))
    {
        if (!hasUVs && entry.contains("texture")) continue;
        const std::string key = entry.at("id");
        choices.emplace_back(key, key + (entry.contains("texture") ? " (UVs)" : ""));
    }
    nativeUi_.Choice(
        body, "Use material", choices,
        [this, object] { return NativeAuthorEntity(object).value("material", std::string()); },
        [this, object](const std::string& value) { SetEntity({{"id", object}, {"patch", {{"material", value}}}}); });
    const auto& objects = document_.at("entities");
    const auto uses = std::count_if(objects.begin(), objects.end(), [&id](const Json& row)
                                    { return row.contains("material") && row.at("material") == id; });
    if (uses > 1) nativeUi_.Label(body, "Shared by " + std::to_string(uses) + " objects.");
    nativeUi_.Button(body, "Make unique for this object", [this, object] { MakeMaterialUnique({{"id", object}}); });
    if (!origin.empty())
        nativeUi_.Label(body, "Source: " + origin +
                                  ". Edit the shared resource, then Save + Cook or reopen the level to refresh. "
                                  "The level retains its link.");
    auto* edit = nativeUi_.Column(body);
    nativeUi_.Enabled(edit, [this, id] { return DefinitionOrigin(id).empty(); });
    nativeUi_.Toggle(edit, "Draw both sides (ROM)",
        [this,id]{ return NativeAuthorMaterial(id).value("double_sided",true); },
        [this,id](bool enabled){ SetMaterial({{"id",id},{"patch",{{"double_sided",enabled}}}}); });
    nativeUi_.Label(edit,"Use both sides for thin sheets. Check winding in Ares.");
    nativeUi_.Choice(
        edit, "Finish", {{"matte", "Matte"}, {"brass", "Brass"}, {"steel", "Steel"}},
        [this, id] { return NativeAuthorMaterial(id).value("finish", std::string("matte")); },
        [this, id](const std::string& value) { SetMaterial({{"id", id}, {"patch", {{"finish", value}}}}); });
    auto* metal = nativeUi_.Column(edit);
    nativeUi_.Visible(metal, [this, id] { return NativeAuthorMaterial(id).value("finish", "matte") != "matte"; });
    nativeUi_.Number(
        metal, "Polish", [this, id] { return NativeAuthorMaterial(id).value("polish", .8); },
        [this, id](double value) { SetMaterial({{"id", id}, {"patch", {{"polish", value}}}}); }, 0, 1, .05, 2);
    nativeUi_.Label(metal, "Use a light tint on curved shapes. Check highlights in Build > Run level in Ares.");
    nativeUi_.Color(
        edit, "Surface RGBA",
        [this, id] { return NativeAuthorColor(NativeAuthorMaterial(id).value("color", Json::array({1, 1, 1, 1}))); },
        [this, id](std::array<float, 4> value)
        {
            for (auto& channel : value)
                channel = std::clamp(channel, 0.f, 1.f);
            SetMaterial({{"id", id}, {"patch", {{"color", value}}}});
        });
    NativeAuthorRgb(
        edit, "Emission RGB",
        [this, id] { return NativeAuthorColor(NativeAuthorMaterial(id).value("emissive", Json::array({0, 0, 0}))); },
        [this, id](std::array<float, 4> value)
        { SetMaterial({{"id", id}, {"patch", {{"emissive", {value[0], value[1], value[2]}}}}}); });
    if (HasMaterialUVs(NativeAuthorEntity(object)))
    {
        auto* images=nativeUi_.Row(edit);
        nativeUi_.Button(images,material.contains("texture") ? "Replace image..." : "Choose image...",
                         [this,id]{ SelectMaterialImage(id); });
        if (material.contains("texture"))
            nativeUi_.Button(images,"Remove image",[this,id]{ SetMaterial({{"id",id},{"patch",{{"texture",nullptr}}}}); });
    }
    if (material.contains("texture"))
    {
        nativeUi_.Toggle(
            edit, "Stream extra detail (ROM)", [this, id] { return NativeAuthorMaterial(id).value("detail", false); },
            [this, id](bool value) { SetMaterial({{"id", id}, {"patch", {{"detail", value}}}}); });
        nativeUi_.Text(edit, [this, id] { return TextureDetailHint(NativeAuthorMaterial(id)); });
        nativeUi_.Text(edit,
                       [this, id]
                       {
                           return "Texture: " +
                                  NativeAuthorMaterial(id).value("texture", Json::object()).value("uri", std::string());
                       });
        nativeUi_.Choice(
            edit, "Pixel format", {{"RGBA16", "RGBA16"}, {"CI4", "CI4"}, {"CI8", "CI8"}},
            [this, id]
            {
                return NativeAuthorMaterial(id).value("texture", Json::object()).value("format", std::string("RGBA16"));
            },
            [this, id](const std::string& value)
            {
                auto texture = NativeAuthorMaterial(id).at("texture");
                texture["format"] = value;
                if (value == "RGBA16")
                    texture.erase("palette");
                SetMaterial({{"id", id}, {"patch", {{"texture", texture}}}});
            });
        for (const std::string key : {"width", "height"})
            nativeUi_.Choice(
                edit, "Cooked " + key, {{"8", "8"}, {"16", "16"}, {"32", "32"}, {"64", "64"}}, [this, id, key]
                { return std::to_string(NativeAuthorMaterial(id).value("texture", Json::object()).value(key, 8)); },
                [this, id, key](const std::string& value)
                {
                    auto texture = NativeAuthorMaterial(id).at("texture");
                    texture[key] = std::stoi(value);
                    SetMaterial({{"id", id}, {"patch", {{"texture", texture}}}});
                });
        nativeUi_.Text(body,
                       [this, id]
                       {
                           const auto current = NativeAuthorMaterial(id);
                           if (!current.contains("texture"))
                               return std::string();
                           const auto memory = TextureFootprint(current.at("texture"));
                           return "Resident pixels + palette: " + std::to_string(memory.pixels + memory.palette) +
                                  " bytes; TMEM pixels: " + std::to_string(memory.tile) + " / " +
                                  std::to_string(memory.tileLimit) +
                                  " bytes; palette: " + std::to_string(memory.palette) + " bytes";
                       });
        if (material.at("texture").contains("palette"))
            nativeUi_.Label(body, "Authored palette: " + std::to_string(material.at("texture").at("palette").size()) +
                                      " colors (edit source resource).");
        nativeUi_.Label(body, "Indexed textures use the upper 2 KiB of TMEM for palette lookup.");
    }
}

void BuildNativeInspector(BKNode* parent)
{
    const auto id = selected_;
    const auto entity = NativeAuthorEntity(id);
    if (entity.empty())
    {
        nativeUi_.Label(parent, "Select an object.");
        return;
    }
    nativeUi_.Label(parent, id + " (" + entity.at("kind").get<std::string>() + ")");
    auto* edit = nativeUi_.Column(parent);
    nativeUi_.Enabled(edit, [this] { return NativeAuthorEditable(); });
    if (streamDraft_.is_object() && streamDraft_.contains("regions") && streamDraft_.at("regions").is_array())
    {
        nativeUi_.Text(edit,
                       [this, id]
                       {
                           const auto home = ObjectRegionHome(id);
                           return home.empty() || home == "MULTIPLE HOMES"
                                      ? "Valid home assignment required before cooking."
                                      : "Home: " + home;
                       });
        std::vector<std::pair<std::string, std::string>> regions{{"", "Unassigned"}};
        for (const auto& row : streamDraft_.at("regions"))
            if (StreamRegion(row))
                regions.emplace_back(StreamText(row, "id"), StreamText(row, "id"));
        nativeUi_.Choice(
            edit, "Home region", regions, [this, id] { return ObjectRegionHome(id); },
            [this, id](const std::string& region)
            {
                if (!region.empty())
                    StreamCommand("assign_region", {{"region", region}, {"ids", Json::array({id})}});
            });
    }
    for (const std::string key : {"position", "rotation", "scale"})
        nativeUi_.Vec3(
            edit, key,
            [this, id, key]
            {
                return NativeAuthorVector(
                    NativeAuthorEntity(id)
                        .value("transform", Json::object())
                        .value(key, key == "scale" ? Json::array({1, 1, 1}) : Json::array({0, 0, 0})));
            },
            [this, id, key](std::array<double, 3> value)
            {
                const double minimum = key == "scale" ? .001 : key == "rotation" ? -3600.0 : -1024.0;
                const double maximum = key == "rotation" ? 3600.0 : 1024.0;
                for (auto& axis : value)
                    axis = std::clamp(axis, minimum, maximum);
                SetEntity({{"id", id}, {"patch", {{"transform", {{key, value}}}}}});
            },
            key == "rotation" ? .25 : .02);
    if (entity.contains("model"))
        nativeUi_.Label(edit, "Model: " + entity.at("model").get<std::string>());
    else if (entity.at("kind") == "static" && entity.contains("collider"))
        nativeUi_.Label(edit, "Collision-only proxy. Position, yaw and scale affect movement and sight/light "
                              "blocking without adding rendered geometry.");
    if (DeletableProp(entity))
        nativeUi_.Toggle(
            edit, "Loot highlight", [this, id] { return NativeAuthorEntity(id).value("loot_highlight", false); },
            [this, id](bool value) { SetEntity({{"id", id}, {"patch", {{"loot_highlight", value}}}}); });
    for (const std::string key : {"radius", "intensity"})
        if (entity.contains(key))
            nativeUi_.Number(
                edit, key, [this, id, key] { return NativeAuthorEntity(id).value(key, 0.0); },
                [this, id, key](double value) { SetEntity({{"id", id}, {"patch", {{key, value}}}}); }, 0,
                key == "intensity" ? 16 : 128, .02, 2);
    if (entity.at("kind") == "light")
        NativeAuthorRgb(
            edit, "Light RGB",
            [this, id] { return NativeAuthorColor(NativeAuthorEntity(id).value("color", Json::array({1, .75, .4}))); },
            [this, id](std::array<float, 4> value)
            { SetEntity({{"id", id}, {"patch", {{"color", {value[0], value[1], value[2]}}}}}); });
    if (entity.contains("material"))
        BuildNativeMaterial(edit, entity.at("material"), id);
    if (entity.at("kind") == "guard")
        BuildNativeEnemy(nativeUi_.Section(edit, "Behavior"), id);
    BuildNativeInteractions(edit, id);
    BuildNativeFloor(edit, id);
    if (entity.at("kind") == "waypoint" || DeletableProp(entity))
        nativeUi_.Button(edit, "Delete object", [this, id] { DeleteEntity({{"id", id}}); });
}

void BuildNativeAssets(BKNode* parent)
{
    nativeUi_.Enabled(parent, [this] { return NativeAuthorEditable(); });
    nativeUi_.Entry(
        parent, "Pack URI", [this] { return std::string(assetPackUri_); },
        [this](const std::string& value) { NativeAuthorBuffer(assetPackUri_, value); }, 255);
    nativeUi_.Entry(
        parent, "Blender export path", [this] { return std::string(blenderScenePath_); },
        [this](const std::string& value) { NativeAuthorBuffer(blenderScenePath_, value); }, 511);
    nativeUi_.Label(parent, "Leave the Blender path empty for one exported checkout. Paths are relative to content/.");
    nativeUi_.Button(parent, "Import Blender changes", [this] { ImportBlenderScene(Json::object()); });
    nativeUi_.Label(parent, "Blender import saves this draft and shared geometry, then refreshes the preview. "
                            "Removed objects are retained; conflicting edits stop the import.");
    nativeUi_.Text(
        parent,
        [this]
        {
            if (blenderImportReport_.value("level", std::string()) != source_.filename().string())
                return std::string();
            return "Last import: " +
                   std::to_string(blenderImportReport_.value("changed_meshes", Json::array()).size()) + " meshes, " +
                   std::to_string(blenderImportReport_.value("updated", Json::array()).size()) + " placements, " +
                   std::to_string(blenderImportReport_.value("added", Json::array()).size()) + " new objects.";
        });
    if (blenderImportReport_.value("level", std::string()) == source_.filename().string() &&
        !blenderImportReport_.value("retained_missing", Json::array()).empty())
    {
        auto* retained = nativeUi_.Section(parent, "Removed in Blender; retained in level", false);
        for (const auto& id : blenderImportReport_.at("retained_missing"))
            nativeUi_.Label(retained, id.get<std::string>());
    }
    nativeUi_.Button(parent, "Import asset pack", [this] { ImportAssetPack({{"uri", std::string(assetPackUri_)}}); });
    std::vector<std::pair<std::string, std::string>> prefabs{{"", "Import a pack / choose prefab"}};
    for (const auto& prefab : PrefabCatalog())
        if (!prefab.contains("enemy_type"))
            prefabs.emplace_back(prefab.at("id"), prefab.at("id"));
    nativeUi_.Choice(
        parent, "Prefab", prefabs, [this] { return selectedPrefab_; },
        [this](const std::string& value) { selectedPrefab_ = value; });
    nativeUi_.Toggle(
        parent, "Highlight new prop", [this] { return highlightNewProp_; },
        [this](bool value) { highlightNewProp_ = value; });
    nativeUi_.Button(
        parent, "Place prop", [this] { AddProp({{"prefab", selectedPrefab_}, {"loot_highlight", highlightNewProp_}}); },
        [this] { return !selectedPrefab_.empty(); });
}

void BuildNativeBlockout(BKNode* parent)
{
    nativeUi_.Enabled(parent, [this] { return NativeAuthorEditable(); });
    nativeUi_.Vec3(
        parent, "Block size (m)", [this] { return std::array<double, 3>{blockSize_[0], blockSize_[1], blockSize_[2]}; },
        [this](std::array<double, 3> value)
        {
            for (int axis = 0; axis < 3; ++axis)
                blockSize_[axis] = static_cast<float>(std::clamp(value[axis], .01, 128.0));
        });
    for (const std::string shape : {"box", "wall", "floor", "platform", "stairs", "doorway"})
        nativeUi_.Button(parent, "Add " + shape,
                         [this, shape]
                         {
                             AuthorCommand("add_blockout",
                                           {{"shape", shape}, {"size", {blockSize_[0], blockSize_[1], blockSize_[2]}}});
                         });
    nativeUi_.Button(parent, "Add floor triangle", [this] { AuthorCommand("add_floor", Json::object()); });
    auto* selection = nativeUi_.Section(parent, "Selection");
    nativeUi_.Text(
        selection, [this]
        { return std::to_string(selection_.size()) + " selected in Objects. Use + to select several objects."; });
    nativeUi_.Vec3(
        selection, "Move selection",
        [this] { return std::array<double, 3>{groupOffset_[0], groupOffset_[1], groupOffset_[2]}; },
        [this](std::array<double, 3> value)
        {
            for (int axis = 0; axis < 3; ++axis)
                groupOffset_[axis] = static_cast<float>(value[axis]);
        });
    nativeUi_.Number(
        selection, "Snap spacing", [this] { return snapMetres_; },
        [this](double value) { snapMetres_ = static_cast<float>(value); }, .001, 128, .05);
    auto* move = nativeUi_.Row(selection);
    nativeUi_.Button(move, "Move",
                     [this]
                     {
                         AuthorCommand("transform_selection",
                                       {{"translation", {groupOffset_[0], groupOffset_[1], groupOffset_[2]}}});
                     });
    nativeUi_.Button(move, "Snap", [this] { AuthorCommand("transform_selection", {{"snap", snapMetres_}}); });
    nativeUi_.Button(move, "Drop to surface", [this] { AuthorCommand("drop_selection", Json::object()); });
    nativeUi_.Number(
        selection, "Group yaw", [this] { return groupYaw_; },
        [this](double value) { groupYaw_ = static_cast<float>(value); }, -3600, 3600, 1, 2);
    nativeUi_.Button(selection, "Rotate group", [this] { AuthorCommand("transform_selection", {{"yaw", groupYaw_}}); });
    nativeUi_.Number(
        selection, "Group scale", [this] { return groupScale_; },
        [this](double value) { groupScale_ = static_cast<float>(value); }, .001, 1024, .05);
    nativeUi_.Button(selection, "Scale group",
                     [this] { AuthorCommand("transform_selection", {{"scale", groupScale_}}); });
    auto* copies = nativeUi_.Row(selection);
    nativeUi_.Button(copies, "Duplicate selection", [this] { AuthorCommand("duplicate_entities", Json::object()); });
    nativeUi_.Button(copies, "Delete selection", [this] { AuthorCommand("delete_entities", Json::object()); });
    auto* groups = nativeUi_.Section(parent, "Groups");
    nativeUi_.Entry(
        groups, "Group name", [this] { return std::string(groupName_); },
        [this](const std::string& value) { NativeAuthorBuffer(groupName_, value); }, 64);
    nativeUi_.Button(groups, "Save group", [this] { AuthorCommand("group_entities", {{"name", groupName_}}); });
    if (document_.contains("groups"))
        for (const auto& [name, ids] : document_.at("groups").items())
            nativeUi_.Button(groups, "Select " + name, [this, name]
                             { AuthorCommand("select_entities", {{"ids", document_.at("groups").at(name)}}); });
    auto* prefabs = nativeUi_.Section(parent, "Encounter prefabs");
    nativeUi_.Entry(
        prefabs, "Prefab name", [this] { return std::string(prefabName_); },
        [this](const std::string& value) { NativeAuthorBuffer(prefabName_, value); }, 64);
    nativeUi_.Button(prefabs, "Save selection as prefab",
                     [this] { AuthorCommand("save_prefab", {{"name", prefabName_}}); });
    if (document_.contains("encounter_prefabs"))
        for (const auto& [name, prefab] : document_.at("encounter_prefabs").items())
            nativeUi_.Button(prefabs, "Place " + name,
                             [this, name] { AuthorCommand("place_prefab", {{"name", name}}); });
    nativeUi_.Text(parent, [this] { return status_; });
}

void BuildNativeEnvironment(BKNode* parent)
{
    nativeUi_.Enabled(parent, [this] { return NativeAuthorEditable(); });
    nativeUi_.Toggle(parent, "Hardware antialiasing (ROM)", [this] { return RenderAA(); },
                     [this](bool value) { SetRenderSettings({{"hardware_aa", value}}); });
    if (!document_.contains("environment"))
    {
        nativeUi_.Button(parent, "Add night environment", [this] { SetEnvironment(Json::object()); });
        return;
    }
    BuildNativeProjectors(parent);
    for (const auto& [key, label] : std::vector<std::pair<std::string, std::string>>{{"ambient", "Shadow fill RGB"},
                                                                                     {"moon_color", "Moon RGB"},
                                                                                     {"fog_color", "Distant fog RGB"},
                                                                                     {"sky_top", "Upper sky RGB"},
                                                                                     {"sky_bottom", "Horizon RGB"}})
        NativeAuthorRgb(
            parent, label,
            [this, key]
            {
                return NativeAuthorColor(
                    document_.value("environment", DefaultEnvironment()).value(key, Json::array({0, 0, 0})));
            },
            [this, key](std::array<float, 4> value) { SetEnvironment({{key, {value[0], value[1], value[2]}}}); });
    nativeUi_.Vec3(
        parent, "Direction toward moon", [this]
        { return NativeAuthorVector(document_.value("environment", DefaultEnvironment()).at("moon_direction")); },
        [this](std::array<double, 3> value)
        {
            for (auto& axis : value)
                axis = std::clamp(axis, -1.0, 1.0);
            SetEnvironment({{"moon_direction", value}});
        },
        .01);
    for (const auto& [key, label] :
         std::vector<std::pair<std::string, std::string>>{{"moon_intensity", "Moon intensity"},
                                                          {"exposure", "Exposure"},
                                                          {"fog_near", "Fog starts (m)"},
                                                          {"fog_far", "Fog full (m)"}})
        nativeUi_.Number(
            parent, label,
            [this, key] { return document_.value("environment", DefaultEnvironment()).at(key).get<double>(); },
            [this, key](double value) { SetEnvironment({{key, value}}); }, key == "exposure" ? .05 : 0,
            key == "moon_intensity" ? 16
            : key == "exposure"     ? 8
                                    : 1024,
            .02, 2);
    nativeUi_.Label(
        parent,
        "Keep shadow fill low and shape visibility with moonlit faces and warm lamps. Roofs and walls block "
        "moonlight and point lights in the game. Exposure changes the image without changing guard perception.");
    nativeUi_.Label(parent, "Save + Cook updates the desktop preview. Build + Play is the reference for N64 "
                            "lighting, fog and contrast.");
}

void BuildNativeCharacter(BKNode* parent, const std::string& id)
{
    if (characterDiagnostics_.contains(id))
    {
        nativeUi_.Label(parent, characterDiagnostics_.at(id).get<std::string>());
        return;
    }
    const auto found = characters_.find(id);
    if (found == characters_.end())
    {
        nativeUi_.Label(parent, "Select a character.");
        return;
    }
    const auto& asset = found->second.data->asset;
    nativeUi_.Button(parent, "Focus guard", [this, id] { FocusCharacter(id); });
    nativeUi_.Label(parent, "N64 cooked keys / shared runtime sampler");
    nativeUi_.Text(parent,
                   [this, id] { return characters_.contains(id) ? characters_.at(id).diagnostic : std::string(); });
    std::vector<std::pair<std::string, std::string>> clips{{"rest", "Rest pose"}};
    for (int index = 0; index < asset.clip_count; ++index)
        clips.emplace_back(asset.clips[index].id, asset.clips[index].id);
    nativeUi_.Choice(
        parent, "Clip", clips,
        [this, id]
        {
            const auto found = characters_.find(id);
            if (found == characters_.end() || found->second.clip < 0)
                return std::string("rest");
            return std::string(found->second.data->asset.clips[found->second.clip].id);
        },
        [this, id](const std::string& value)
        { SetAnimation({{"id", id}, {"clip", value}, {"time", 0}, {"playing", false}}); });
    auto* playback = nativeUi_.Column(parent);
    nativeUi_.Enabled(playback, [this, id] { return characters_.contains(id) && characters_.at(id).clip >= 0; });
    nativeUi_.Toggle(
        playback, "Play animation", [this, id] { return characters_.contains(id) && characters_.at(id).playing; },
        [this, id](bool value) { SetAnimation({{"id", id}, {"playing", value}}); });
    nativeUi_.Button(playback, "Reset pose time",
                     [this, id] { SetAnimation({{"id", id}, {"time", 0}, {"playing", false}}); });
    const double duration = found->second.clip < 0 ? 1 : asset.clips[found->second.clip].duration;
    nativeUi_.Number(
        playback, "Time (seconds)",
        [this, id] { return characters_.contains(id) ? static_cast<double>(characters_.at(id).time) : 0.0; },
        [this, id](double value) { SetAnimation({{"id", id}, {"time", value}, {"playing", false}}); }, 0, duration,
        .01);
    auto* blend = nativeUi_.Section(parent, "Blend preview", false);
    nativeUi_.Choice(
        blend, "Blend toward", clips,
        [this, id]
        {
            const auto found = characters_.find(id);
            if (found == characters_.end() || found->second.blendClip < 0)
                return std::string("rest");
            return std::string(found->second.data->asset.clips[found->second.blendClip].id);
        },
        [this, id](const std::string& value) { SetAnimation({{"id", id}, {"blend_clip", value}}); });
    nativeUi_.Number(
        blend, "Blend weight",
        [this, id] { return characters_.contains(id) ? static_cast<double>(characters_.at(id).blend) : 0.0; },
        [this, id](double value) { SetAnimation({{"id", id}, {"blend", value}}); }, 0, 1, .01, 2);
    nativeUi_.Label(blend, "Both clips sample the displayed time. Gameplay chooses its own clip times and weights.");
    auto* attention = nativeUi_.Section(parent, "Head attention");
    nativeUi_.Enabled(attention,
                      [this, id] { return characters_.contains(id) && characters_.at(id).data->asset.head_bone >= 0; });
    nativeUi_.Number(
        attention, "Attention yaw",
        [this, id] { return characters_.contains(id) ? static_cast<double>(characters_.at(id).headYaw) : 0.0; },
        [this, id](double value) { SetAnimation({{"id", id}, {"head_yaw", value}}); }, -45, 45, .5, 1);
    nativeUi_.Number(
        attention, "Attention pitch",
        [this, id] { return characters_.contains(id) ? static_cast<double>(characters_.at(id).headPitch) : 0.0; },
        [this, id](double value) { SetAnimation({{"id", id}, {"head_pitch", value}}); }, -25, 25, .5, 1);
    if (asset.head_bone < 0)
        nativeUi_.Label(parent, "This rig has no head attention joint.");
    nativeUi_.Label(parent, std::to_string(asset.bone_count) + " bones | " + std::to_string(asset.clip_count) +
                                " clips | " + std::to_string(asset.encoded_bytes / 1024.0) + " KiB key payload");
    nativeUi_.Label(parent, "Preview controls do not change saved gameplay behavior. Lighting remains the desktop "
                            "preview. Use Build > Run level in Ares to check the ROM.");
    nativeUi_.Label(parent, found->second.dynamicMesh ? "Connected triangles use exact one-weight deformation."
                                                      : "Rigid joint parts need uniform entity scale.");
}

void BuildNativeAuthoring()
{
    if (auto* panel = NativePanel("Levels"))
        BuildNativeLevels(panel);
    if (auto* panel = NativePanel("Objects"))
        BuildNativeObjects(panel);
    if (auto* panel = NativePanel("Inspector"))
        BuildNativeInspector(panel);
    if (auto* panel = NativePanel("Assets"))
        BuildNativeAssets(panel);
    if (auto* panel = NativePanel("Blockout & Groups"))
        BuildNativeBlockout(panel);
    if (auto* panel = NativePanel("Environment"))
        BuildNativeEnvironment(panel);
    if (auto* panel = NativePanel("Animation"))
        BuildNativeCharacter(panel, selected_);
}
