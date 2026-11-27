struct NativeStreamBoundsDraft
{
    Json source;
    std::array<double, 3> minimum{-1, -1, -1}, maximum{1, 1, 1};
    bool pending = false;
};
std::map<std::string, NativeStreamBoundsDraft> nativeStreamBoundsDrafts_;
std::string nativeStreamBoundsSource_;
std::string nativeNewRegion_ = "new-region", nativeRenameRegion_ = "renamed-region", nativeDeleteRegion_;
std::string nativeNewGate_ = "new-gate", nativeReverseGate_ = "return-gate";
struct NativeStreamHit
{
    std::string kind, id;
    float x, y, width, height;
};
std::map<uint32_t, std::vector<NativeStreamHit>> nativeStreamHits_;

bool NativeStreamEditable() const
{
    return !engine_.IsPlaying() && !Busy() && pendingAction_.empty();
}
const Json* NativeStreamRow(const std::string& kind, const std::string& id) const
{
    const char* key = kind == "gate" ? "transitions" : "regions";
    if (!streamDraft_.is_object() || !streamDraft_.contains(key) || !streamDraft_.at(key).is_array())
        return nullptr;
    for (const auto& row : streamDraft_.at(key))
        if (StreamText(row, "id") == id)
            return &row;
    return nullptr;
}
std::vector<std::pair<std::string, std::string>> NativeRegionChoices(bool empty = false) const
{
    std::vector<std::pair<std::string, std::string>> choices;
    if (empty)
        choices.emplace_back("", "No reassignment");
    if (streamDraft_.is_object() && streamDraft_.contains("regions") && streamDraft_.at("regions").is_array())
        for (const auto& row : streamDraft_.at("regions"))
            if (StreamRegion(row))
            {
                const auto id = StreamText(row, "id");
                choices.emplace_back(id, id);
            }
    return choices;
}
void NativeStreamMutation(const std::string& operation, const Json& args)
{
    StreamCommand(operation, args);
    RebuildNativeUi();
}
NativeStreamBoundsDraft& NativeStreamBounds(const std::string& kind, const std::string& id, const std::string& field)
{
    if (nativeStreamBoundsSource_ != source_.generic_string())
    {
        nativeStreamBoundsSource_ = source_.generic_string();
        nativeStreamBoundsDrafts_.clear();
        nativeDeleteRegion_.clear();
    }
    auto [it, inserted] = nativeStreamBoundsDrafts_.try_emplace(kind + ":" + id + ":" + field);
    auto& draft = it->second;
    const auto* row = NativeStreamRow(kind, id);
    const Json value = row && row->contains(field) ? row->at(field) : Json();
    if (inserted || (!draft.pending && draft.source != value))
    {
        draft = NativeStreamBoundsDraft{};
        draft.source = value;
        float lo[3], hi[3];
        if (ReadStreamBounds(Json{{"bounds", value}}, lo, hi))
            for (int axis = 0; axis < 3; ++axis)
            {
                draft.minimum[axis] = lo[axis];
                draft.maximum[axis] = hi[axis];
            }
    }
    return draft;
}
void NativeBuildStreamBounds(BKNode* parent, const std::string& kind, const std::string& id, const std::string& field,
                             const std::string& label)
{
    auto* section = nativeUi_.Section(parent, label, false);
    NativeStreamBounds(kind, id, field);
    nativeUi_.Vec3(
        section, "Minimum (m)", [this, kind, id, field] { return NativeStreamBounds(kind, id, field).minimum; },
        [this, kind, id, field](std::array<double, 3> value)
        {
            auto& draft = NativeStreamBounds(kind, id, field);
            draft.minimum = value;
            draft.pending = true;
        },
        .05);
    nativeUi_.Vec3(
        section, "Maximum (m)", [this, kind, id, field] { return NativeStreamBounds(kind, id, field).maximum; },
        [this, kind, id, field](std::array<double, 3> value)
        {
            auto& draft = NativeStreamBounds(kind, id, field);
            draft.maximum = value;
            draft.pending = true;
        },
        .05);
    nativeUi_.Text(section,
                   [this, kind, id, field]
                   {
                       const auto& draft = NativeStreamBounds(kind, id, field);
                       const auto* row = NativeStreamRow(kind, id);
                       if (!row)
                           return std::string("This source row no longer exists.");
                       const Json current = row->contains(field) ? row->at(field) : Json();
                       if (draft.pending && draft.source != current)
                           return std::string("Source changed while editing. Discard these bounds and retry.");
                       for (int axis = 0; axis < 3; ++axis)
                           if (!std::isfinite(draft.minimum[axis]) || !std::isfinite(draft.maximum[axis]) ||
                               draft.minimum[axis] >= draft.maximum[axis])
                               return std::string("Minimum must be finite and below maximum on every axis.");
                       return std::string(draft.pending ? "Unapplied bounds; Apply validates and creates one Undo step."
                                                        : "Bounds match the paired draft.");
                   });
    auto* actions = nativeUi_.Row(section);
    nativeUi_.Button(
        actions, "Apply bounds",
        [this, kind, id, field]
        {
            auto& draft = NativeStreamBounds(kind, id, field);
            const auto* row = NativeStreamRow(kind, id);
            if (!row)
                throw std::runtime_error("Stream source row no longer exists");
            const Json current = row->contains(field) ? row->at(field) : Json();
            if (current != draft.source)
                throw std::runtime_error("Bounds changed outside this draft; discard and retry");
            const Json bounds = {draft.minimum, draft.maximum};
            NativeStreamMutation(kind == "gate" ? "set_transition" : "set_region",
                                 {{"id", id}, {"patch", {{field, bounds}}}});
            draft.source = bounds;
            draft.pending = false;
        },
        [this, kind, id, field] { return NativeStreamEditable() && NativeStreamBounds(kind, id, field).pending; });
    nativeUi_.Button(actions, "Discard bounds",
                     [this, kind, id, field]
                     {
                         nativeStreamBoundsDrafts_.erase(kind + ":" + id + ":" + field);
                         NativeStreamBounds(kind, id, field);
                         RebuildNativeUi();
                     });
    auto* handles = nativeUi_.Row(section);
    nativeUi_.Button(handles, "Select",
                     [this, kind, id]
                     {
                         SelectStreamRow(kind, id);
                         RebuildNativeUi();
                     });
    for (const std::string end : {"minimum", "maximum", "center"})
        nativeUi_.Button(
            handles, "Move " + end,
            [this, kind, id, field, end]
            {
                SelectStreamBounds({{"kind", kind}, {"id", id}, {"field", field}, {"handle", end}});
                RebuildNativeUi();
            },
            [this] { return NativeStreamEditable(); });
}
void NativeBuildStreamCapacity(BKNode* parent, const Json& capacity, const std::string& label)
{
    auto* section = nativeUi_.Section(parent, label, false);
    if (!capacity.is_object())
    {
        nativeUi_.Label(section, "Validate or recook for a capacity witness.");
        return;
    }
    nativeUi_.Label(section, "Regions " + std::to_string(capacity.value("regions", Json::array()).size()) +
                                 " / 5; triangles " + std::to_string(capacity.value("triangle_count", 0u)) +
                                 " / 1440; groups " + std::to_string(capacity.value("group_count", 0u)) + " / 64");
    nativeUi_.Label(section,
                    "Boxes, floors and barriers " +
                        std::to_string(capacity.value("collider_count", 0u) + capacity.value("floor_count", 0u) +
                                       capacity.value("barrier_count", 0u)) +
                        " / 400; floors " + std::to_string(capacity.value("floor_count", 0u)) + " / 128");
    nativeUi_.Label(section, "Models " + std::to_string(capacity.value("model_count", 0u)) +
                                 " / 128; decoded chunk bytes " + std::to_string(capacity.value("chunk_bytes", 0u)));
}
void NativeBuildStreamPreview(BKNode* parent)
{
    auto* preview = nativeUi_.Section(parent, "Cooked runtime preview");
    nativeUi_.Label(preview, "Authoring shows all source objects. Runtime preview shows "
                             "only the complete published cooked bank.");
    auto* actions = nativeUi_.Row(preview);
    nativeUi_.Button(
        actions, StreamPreviewActive() ? "Recook preview" : "Cook preview",
        [this]
        {
            StreamPreviewCommand("start_stream_preview", {{"automatic", previewAutomatic_}});
            RebuildNativeUi();
        },
        [this] { return NativeStreamEditable(); });
    nativeUi_.Button(
        actions, "Authoring view",
        [this]
        {
            StopStreamPreview();
            RebuildNativeUi();
        },
        [this] { return StreamPreviewActive() && NativeStreamEditable(); });
    nativeUi_.Button(
        actions, "Step preview",
        [this]
        {
            StreamPreviewCommand("step_stream_preview", {{"ticks", 1}});
            RebuildNativeUi();
        },
        [this] { return StreamPreviewActive() && NativeStreamEditable(); });
    nativeUi_.Toggle(
        preview, "Live preview camera", [this] { return previewAutomatic_; },
        [this](bool value)
        {
            previewAutomatic_ = value;
            if (StreamPreviewActive())
                StreamPreviewCommand("set_stream_preview_transport", {{"automatic", value}});
        });
    nativeUi_.Toggle(
        preview, "Streaming overlays", [this] { return streamOverlays_; },
        [this](bool value) { streamOverlays_ = value; });
    nativeUi_.Text(preview,
                   [this]
                   {
                       const auto& state = NativeDiagnosticSnapshot("preview");
                       if (!StreamPreviewActive())
                           return std::string("Full authoring view");
                       return state.value("stale_draft", false)
                                  ? std::string("STALE DRAFT: recook to update the published snapshot.")
                                  : std::string("Current cooked snapshot");
                   });
    for (const auto& [key, label] :
         std::vector<std::pair<std::string, std::string>>{{"cooked_source_sha256", "Cooked source"},
                                                          {"cooked_partition_sha256", "Cooked partition"},
                                                          {"package_sha256", "Mission package"},
                                                          {"play_fingerprint", "Play snapshot"}})
        nativeUi_.Text(preview,
                       [this, key, label]
                       {
                           return label + ": " +
                                  NativeDiagnosticSnapshot("preview")
                                      .value("identity", Json::object())
                                      .value(key, std::string("unavailable"));
                       });
    nativeUi_.Text(preview,
                   [this]
                   {
                       const auto& state = NativeDiagnosticSnapshot("preview");
                       const auto stream = state.value("stream", Json::object());
                       return "Published " + StatusText(stream, "published_mask") + "; physical " +
                              StatusText(stream, "physical_mask") + "; pending " + StatusText(stream, "pending_mask") +
                              "; triangles " + StatusText(state, "rendered_triangles");
                   });
    nativeUi_.Text(preview,
                   [this]
                   {
                       const auto& state = NativeDiagnosticSnapshot("preview");
                       const auto stream = state.value("stream", Json::object());
                       if (state.value("camera_outside_regions", false))
                           return std::string("Camera is outside authored regions; retaining the "
                                              "last valid visibility anchor.");
                       if (stream.value("preparing", false))
                           return std::string("Preparing candidate: CPU ") +
                                  (stream.value("cpu_ready", false) ? "ready" : "pending") + ", renderer " +
                                  (stream.value("gpu_ready", false) ? "ready" : "pending") +
                                  ". Published view stays complete.";
                       return state.value("error", std::string());
                   });
    const auto selection = StreamPreviewState().value("selection", Json::object());
    if (!selection.value("region", std::string()).empty())
    {
        auto* visible = nativeUi_.Section(preview, "Selected visibility");
        nativeUi_.Label(visible, "Region " + selection.value("region", std::string()) + "; gate " +
                                     selection.value("transition", std::string()));
        for (const auto& [key, label] :
             std::vector<std::pair<std::string, std::string>>{{"stable_set", "Stable visible set"},
                                                              {"destination_set", "Destination visible set"},
                                                              {"transition_union", "Transition union"}})
        {
            auto* list = nativeUi_.Section(visible, label, false);
            for (const auto& id : selection.value(key, Json::array()))
                if (id.is_string())
                    nativeUi_.Button(list, id.get<std::string>(),
                                     [this, id = id.get<std::string>()]
                                     {
                                         SelectStreamRow("region", id);
                                         RebuildNativeUi();
                                     });
        }
        NativeBuildStreamCapacity(visible, selection.value("stable_capacity", Json()), "Stable set capacity");
        if (!selection.value("transition", std::string()).empty())
            NativeBuildStreamCapacity(visible, selection.value("union_capacity", Json()), "Transition union capacity");
        for (const auto& outgoing : selection.value("outgoing", Json::array()))
        {
            const auto id = outgoing.value("transition", std::string());
            auto* opening = nativeUi_.Section(
                visible, "Opening " + id + " to " + outgoing.value("destination_region", std::string()), false);
            nativeUi_.Button(opening, "Select opening",
                             [this, id]
                             {
                                 SelectStreamRow("gate", id);
                                 RebuildNativeUi();
                             });
            for (const auto& peer : outgoing.value("transition_union", Json::array()))
                if (peer.is_string())
                    nativeUi_.Label(opening, peer.get<std::string>());
            NativeBuildStreamCapacity(opening, outgoing.value("union_capacity", Json()), "Opening union capacity");
        }
        if (selection.value("witness_stale", false))
            nativeUi_.Label(visible, "Capacity witness belongs to the previous cook; "
                                     "validate or recook this draft.");
    }
    auto* transport = nativeUi_.Section(preview, "Delayed-load controls", false);
    const auto integer = [this, transport](const std::string& label, int* value, int minimum, int maximum)
    {
        nativeUi_.Number(
            transport, label, [value] { return double(*value); },
            [value](double next) { *value = static_cast<int>(std::llround(next)); }, minimum, maximum, 1, 0);
    };
    integer("Read delay (ticks)", &previewReadDelay_, 0, 600);
    integer("Read slice (bytes)", &previewReadSlice_, 1, 1048576);
    integer("Renderer delay (ticks)", &previewRendererDelay_, 0, 600);
    integer("RSP delay (ticks)", &previewRspDelay_, 0, 600);
    integer("RDP delay (ticks)", &previewRdpDelay_, 0, 600);
    nativeUi_.Button(
        transport, "Apply transport",
        [this]
        {
            StreamPreviewCommand("set_stream_preview_transport", {{"read_delay_ticks", previewReadDelay_},
                                                                  {"read_slice_bytes", previewReadSlice_},
                                                                  {"renderer_delay_ticks", previewRendererDelay_},
                                                                  {"rsp_delay_ticks", previewRspDelay_},
                                                                  {"rdp_delay_ticks", previewRdpDelay_}});
        },
        [this] { return StreamPreviewActive() && NativeStreamEditable(); });
    nativeUi_.Label(preview, "Blue: ownership; cyan: activation; orange: gates; yellow: "
                             "pending; green: published; purple: physical residency.");
}
void NativeBuildRegion(BKNode* parent, const std::string& id,
                       const std::vector<std::pair<std::string, std::string>>& regions)
{
    auto* section =
        nativeUi_.Section(parent, "Region " + id, streamSelectionKind_ == "region" && streamSelectionId_ == id);
    nativeUi_.Button(section, "Select region",
                     [this, id]
                     {
                         SelectStreamRow("region", id);
                         RebuildNativeUi();
                     });
    NativeBuildStreamBounds(section, "region", id, "bounds", "Geometry ownership bounds");
    nativeUi_.Button(
        section, "Fit bounds to owned objects", [this, id] { NativeStreamMutation("fit_region_bounds", {{"id", id}}); },
        [this] { return NativeStreamEditable(); });
    if (StreamText(streamDraft_, "visibility") == "authored-sets")
    {
        NativeBuildStreamBounds(section, "region", id, "activation_bounds", "Player activation bounds");
        auto* working = nativeUi_.Section(section, "Conservative visible working set", false);
        nativeUi_.Label(working, "Include every region visible from this activation area; a "
                                 "neighbor is only a prefetch hint.");
        for (const auto& [peer, label] : regions)
        {
            auto* toggle = nativeUi_.Toggle(
                working, label,
                [this, id, peer]
                {
                    const auto* row = NativeStreamRow("region", id);
                    if (!row)
                        return false;
                    const auto list = row->value("working_set", Json::array({id}));
                    return list.is_array() && std::find(list.begin(), list.end(), Json(peer)) != list.end();
                },
                [this, id, peer](bool value)
                {
                    const auto* row = NativeStreamRow("region", id);
                    if (!row)
                        throw std::runtime_error("Region no longer exists");
                    auto list = row->value("working_set", Json::array({id}));
                    if (!list.is_array())
                        list = Json::array({id});
                    list.erase(std::remove(list.begin(), list.end(), Json(peer)), list.end());
                    if (value)
                        list.push_back(peer);
                    NativeStreamMutation("set_region", {{"id", id}, {"patch", {{"working_set", list}}}});
                });
            nativeUi_.Enabled(toggle, [this, id, peer] { return NativeStreamEditable() && id != peer; });
        }
    }
    nativeUi_.Text(section,
                   [this, id]
                   {
                       const auto* row = NativeStreamRow("region", id);
                       if (!row || !row->contains("entities") || !row->at("entities").is_array())
                           return std::string("Home entities must be an array of object IDs.");
                       return "Home objects: " + std::to_string(row->at("entities").size());
                   });
    auto* neighbors = nativeUi_.Section(section, "Prefetch neighbors", false);
    for (const auto& [peer, label] : regions)
        if (peer != id)
        {
            auto* toggle = nativeUi_.Toggle(
                neighbors, label,
                [this, id, peer]
                {
                    const auto* row = NativeStreamRow("region", id);
                    if (!row)
                        return false;
                    const auto list = row->value("neighbors", Json::array());
                    return list.is_array() && std::find(list.begin(), list.end(), Json(peer)) != list.end();
                },
                [this, id, peer](bool value)
                {
                    const auto* row = NativeStreamRow("region", id);
                    if (!row)
                        throw std::runtime_error("Region no longer exists");
                    auto list = row->value("neighbors", Json::array());
                    if (!list.is_array())
                        list = Json::array();
                    list.erase(std::remove(list.begin(), list.end(), Json(peer)), list.end());
                    if (value)
                        list.push_back(peer);
                    NativeStreamMutation("set_region", {{"id", id}, {"patch", {{"neighbors", list}}}});
                });
            nativeUi_.Enabled(toggle, [this] { return NativeStreamEditable(); });
        }
}
void BuildNativeStreaming()
{
    auto* panel = NativePanel("Streaming");
    if (!panel)
        return;
    if (!StreamingInfo())
    {
        nativeUi_.Label(panel, "This scene uses the resident level format; no "
                               "streaming partition is active.");
        return;
    }
    NativeBuildStreamPreview(panel);
    nativeUi_.Text(panel,
                   [this]
                   {
                       const auto* info = StreamingInfo();
                       return "Partition: " +
                              (info ? info->value("mission_manifest", std::string()) : std::string("unavailable"));
                   });
    if (!streamDraft_.is_object() || !streamDraft_.contains("regions") || !streamDraft_.at("regions").is_array())
    {
        nativeUi_.Label(panel, "Partition regions must be an array. Repair the manifest "
                               "structure and reload; scene editing remains available.");
        return;
    }
    const auto regions = NativeRegionChoices();
    auto* author = nativeUi_.Section(panel, "Partition authoring");
    nativeUi_.Enabled(author, [this] { return NativeStreamEditable(); });
    nativeUi_.Choice(
        author, "Visibility",
        {{"door-distance", "Door distance"},
         {"all-regions", "All regions"},
         {"authored-sets", "Authored working sets"}},
        [this] { return StreamText(streamDraft_, "visibility", "door-distance"); }, [this](const std::string& value)
        { NativeStreamMutation("set_streaming", {{"patch", {{"visibility", value}}}}); });
    nativeUi_.Choice(
        author, "Entry region", regions, [this] { return StreamText(streamDraft_, "entry_region"); },
        [this](const std::string& value)
        { NativeStreamMutation("set_streaming", {{"patch", {{"entry_region", value}}}}); });
    nativeUi_.Text(author,
                   [this]
                   {
                       return StreamText(streamDraft_, "visibility") == "all-regions"
                                  ? std::string("Open exterior: all region chunks stay resident "
                                                "until visibility is proven.")
                                  : std::string("Geometry and collision must fit every reachable "
                                                "working set and transition union.");
                   });
    nativeUi_.Text(author,
                   [this]
                   {
                       return dirty_ ? std::string("Unsaved paired draft. Undo, Redo and Save + "
                                                   "Cook apply to scene and partition.")
                                     : std::string("Scene and partition match the saved source.");
                   });
    nativeUi_.Button(author, "Validate draft",
                     [this]
                     {
                         RefreshDraft();
                         RebuildNativeUi();
                     });
    nativeUi_.Text(
        author,
        [this]
        {
            const auto* info = StreamingInfo();
            const auto status = info ? info->value("status", Json::object()) : Json::object();
            if (!status.value("valid", false))
                return "Region cook needs repair: " + status.value("error", std::string("validation unavailable"));
            return "Directory " + std::to_string(status.value("directory_bytes", 0u)) + " bytes; ROM " +
                   std::to_string(status.value("package_bytes", 0u)) + " bytes; neighbor overlap " +
                   std::to_string(status.value("peak_neighbor_overlap_chunk_bytes", 0u)) + " bytes; resident regions " +
                   std::to_string(status.value("max_resident_regions", 0u)) + " / 5";
        });
    nativeUi_.Label(author, "Renderer, banks, slots, gameplay, audio and display "
                            "costs are additional.");
    auto* lifecycle = nativeUi_.Section(author, "Create, rename and delete regions", false);
    nativeUi_.Entry(
        lifecycle, "New region ID", [this] { return nativeNewRegion_; },
        [this](const std::string& value) { nativeNewRegion_ = value; }, 64);
    nativeUi_.Button(lifecycle, "Create empty region",
                     [this]
                     {
                         const auto id = nativeNewRegion_;
                         NativeStreamMutation("create_region", {{"id", id}, {"bounds", {{-1, -1, -1}, {1, 3, 1}}}});
                         SelectStreamRow("region", id);
                     });
    nativeUi_.Label(lifecycle, "New and duplicated regions start empty. Assign "
                               "homes and fit bounds before cooking.");
    nativeUi_.Choice(
        lifecycle, "Selected region", regions,
        [this] { return streamSelectionKind_ == "region" ? streamSelectionId_ : std::string(); },
        [this](const std::string& id)
        {
            SelectStreamRow("region", id);
            RebuildNativeUi();
        });
    nativeUi_.Entry(
        lifecycle, "Replacement region ID", [this] { return nativeRenameRegion_; },
        [this](const std::string& value) { nativeRenameRegion_ = value; }, 64);
    nativeUi_.Button(
        lifecycle, "Rename selected region",
        [this]
        {
            const auto id = streamSelectionId_, next = nativeRenameRegion_;
            NativeStreamMutation("rename_region", {{"id", id}, {"new_id", next}});
            SelectStreamRow("region", next);
        },
        [this] { return NativeStreamEditable() && streamSelectionKind_ == "region" && SelectedStreamRow(); });
    nativeUi_.Button(
        lifecycle, "Duplicate selected to new region ID",
        [this]
        {
            const auto id = streamSelectionId_, next = nativeNewRegion_;
            NativeStreamMutation("duplicate_region", {{"id", id}, {"new_id", next}});
            SelectStreamRow("region", next);
        },
        [this] { return NativeStreamEditable() && streamSelectionKind_ == "region" && SelectedStreamRow(); });
    nativeUi_.Choice(
        lifecycle, "Reassign deleted region's objects", NativeRegionChoices(true), [this] { return regionReassign_; },
        [this](const std::string& value) { regionReassign_ = value; });
    nativeUi_.Button(
        lifecycle, "Delete selected region...",
        [this]
        {
            nativeDeleteRegion_ = streamSelectionId_;
            RebuildNativeUi();
        },
        [this] { return NativeStreamEditable() && streamSelectionKind_ == "region" && SelectedStreamRow(); });
    if (!nativeDeleteRegion_.empty())
    {
        nativeUi_.Label(lifecycle, "Confirm deleting " + nativeDeleteRegion_ +
                                       " and repairing its gates and visible sets. "
                                       "Owned objects require reassignment.");
        nativeUi_.Button(lifecycle, "Delete and repair",
                         [this]
                         {
                             Json args = {{"id", nativeDeleteRegion_}};
                             if (!regionReassign_.empty())
                                 args["reassign_to"] = regionReassign_;
                             NativeStreamMutation("delete_region", args);
                             ClearStreamBoundsHandle();
                             streamSelectionId_.clear();
                             nativeDeleteRegion_.clear();
                         });
        nativeUi_.Button(lifecycle, "Cancel deletion",
                         [this]
                         {
                             nativeDeleteRegion_.clear();
                             RebuildNativeUi();
                         });
    }
    nativeUi_.Text(author,
                   [this]
                   {
                       const auto summary = StreamCommand("get_streaming", Json::object());
                       const auto homes = summary.value("homes", Json::object());
                       return "Homes: " + std::to_string(homes.value("unassigned", Json::array()).size()) +
                              " unresolved; " + std::to_string(homes.value("multiply_owned", Json::array()).size()) +
                              " duplicate; " + std::to_string(homes.value("missing_entities", Json::array()).size()) +
                              " missing.";
                   });
    for (const auto& row : streamDraft_.at("regions"))
    {
        if (StreamRegion(row))
            NativeBuildRegion(author, StreamText(row, "id"), regions);
        else
            nativeUi_.Label(author, "Malformed region: each row needs an object with a string ID.");
    }
    if (StreamText(streamDraft_, "visibility") == "authored-sets")
    {
        auto* gates = nativeUi_.Section(author, "Directed transition gates", false);
        nativeUi_.Label(gates, "Gate blockers must span body and jump range. Working sets "
                               "must independently preserve visible architecture.");
        if (streamDraft_.contains("transitions") && streamDraft_.at("transitions").is_array())
            for (const auto& gate : streamDraft_.at("transitions"))
            {
                const auto id = StreamText(gate, "id");
                if (id.empty())
                {
                    nativeUi_.Label(gates, "Malformed transition ID; repair the manifest and reload.");
                    continue;
                }
                auto* section =
                    nativeUi_.Section(gates, "Gate " + id, streamSelectionKind_ == "gate" && streamSelectionId_ == id);
                for (const std::string key : {"from", "to"})
                    nativeUi_.Choice(
                        section, key == "from" ? "From region" : "To region", regions,
                        [this, id, key]
                        {
                            const auto* row = NativeStreamRow("gate", id);
                            return row ? StreamText(*row, key.c_str()) : std::string();
                        },
                        [this, id, key](const std::string& value)
                        { NativeStreamMutation("set_transition", {{"id", id}, {"patch", {{key, value}}}}); });
                std::vector<std::pair<std::string, std::string>> doors{{"", "Open gate"}};
                for (const auto& row : document_.at("entities"))
                    if (row.value("kind", std::string()) == "door")
                    {
                        const auto door = row.at("id").get<std::string>();
                        doors.emplace_back(door, door);
                    }
                nativeUi_.Choice(
                    section, "Door", doors,
                    [this, id]
                    {
                        const auto* row = NativeStreamRow("gate", id);
                        return row ? StreamText(*row, "door") : std::string();
                    },
                    [this, id](const std::string& value)
                    {
                        NativeStreamMutation(
                            "set_transition",
                            {{"id", id}, {"patch", {{"door", value.empty() ? Json(nullptr) : Json(value)}}}});
                    });
                NativeBuildStreamBounds(section, "gate", id, "bounds", "Gate blocker bounds");
                nativeUi_.Button(section, "Delete gate",
                                 [this, id] { NativeStreamMutation("delete_transition", {{"id", id}}); });
            }
        auto* create = nativeUi_.Section(gates, "Create gate", false);
        nativeUi_.Entry(
            create, "New gate ID", [this] { return nativeNewGate_; },
            [this](const std::string& value) { nativeNewGate_ = value; }, 64);
        nativeUi_.Toggle(
            create, "Both travel directions", [this] { return pairedGate_; },
            [this](bool value) { pairedGate_ = value; });
        nativeUi_.Entry(
            create, "Reverse gate ID", [this] { return nativeReverseGate_; },
            [this](const std::string& value) { nativeReverseGate_ = value; }, 64);
        nativeUi_.Choice(
            create, "From region", regions, [this] { return newTransitionFrom_; },
            [this](const std::string& value) { newTransitionFrom_ = value; });
        nativeUi_.Choice(
            create, "To region", regions, [this] { return newTransitionTo_; },
            [this](const std::string& value) { newTransitionTo_ = value; });
        nativeUi_.Vec3(
            create, "New gate minimum",
            [this] { return std::array<double, 3>{newGateMinimum_[0], newGateMinimum_[1], newGateMinimum_[2]}; },
            [this](std::array<double, 3> value)
            {
                for (int axis = 0; axis < 3; ++axis)
                    newGateMinimum_[axis] = float(value[axis]);
            });
        nativeUi_.Vec3(
            create, "New gate maximum",
            [this] { return std::array<double, 3>{newGateMaximum_[0], newGateMaximum_[1], newGateMaximum_[2]}; },
            [this](std::array<double, 3> value)
            {
                for (int axis = 0; axis < 3; ++axis)
                    newGateMaximum_[axis] = float(value[axis]);
            });
        nativeUi_.Button(
            create, "Add directed gate",
            [this]
            {
                const Json bounds = {{newGateMinimum_[0], newGateMinimum_[1], newGateMinimum_[2]},
                                     {newGateMaximum_[0], newGateMaximum_[1], newGateMaximum_[2]}};
                if (pairedGate_)
                    NativeStreamMutation("add_transition_pair", {{"id", nativeNewGate_},
                                                                 {"reverse_id", nativeReverseGate_},
                                                                 {"from", newTransitionFrom_},
                                                                 {"to", newTransitionTo_},
                                                                 {"bounds", bounds}});
                else
                    NativeStreamMutation(
                        "add_transition",
                        {{"id", nativeNewGate_},
                         {"patch", {{"from", newTransitionFrom_}, {"to", newTransitionTo_}, {"bounds", bounds}}}});
            });
    }
    auto* homes = nativeUi_.Section(author, "Object homes", false);
    nativeUi_.Text(homes,
                   [this]
                   {
                       return selected_.empty() ? std::string("Select objects to assign their region home.")
                                                : "Selected " + selected_ + "; home " + ObjectRegionHome(selected_);
                   });
    nativeUi_.Choice(
        homes, "Selection home", regions, [this] { return ObjectRegionHome(selected_); },
        [this](const std::string& value) { NativeStreamMutation("assign_region", {{"region", value}}); });
    const auto summary = StreamCommand("get_streaming", Json::object()).value("homes", Json::object());
    for (const std::string key : {"unassigned", "multiply_owned", "missing_entities"})
    {
        auto* group = nativeUi_.Section(homes, StatusLabel(key), false);
        for (const auto& value : summary.value(key, Json::array()))
            if (value.is_string())
            {
                const auto id = value.get<std::string>();
                nativeUi_.Button(
                    group, id,
                    [this, id]
                    {
                        SelectResourceWitness({{"kind", "object"}, {"id", id}});
                        RebuildNativeUi();
                    },
                    [this, id] { return NativeStreamEditable() && Entity(id); });
            }
    }
    nativeUi_.Label(panel, "Select a minimum, maximum or center handle, then move it in "
                           "the viewport. Each completed drag is one paired Undo step.");
}
void NativeStreamOverlay(uint32_t viewId, BKNode*, BuiRaster* raster, const int* rect)
{
    auto& hits = nativeStreamHits_[viewId];
    hits.clear();
    if (!raster || !rect || rect[2] <= 0 || rect[3] <= 0 || !StreamingInfo())
        return;
    BUI_raster_set_font(raster, nullptr, 0);
    const auto preview = StreamPreviewState();
    const bool stale = preview.value("stale_draft", false);
    const std::string title = engine_.IsPlaying() ? "NATIVE PLAY | PUBLISHED BANK"
                              : StreamPreviewActive()
                                  ? (stale ? "COOKED PREVIEW | STALE DRAFT" : "COOKED PREVIEW | PUBLISHED BANK")
                                  : "FULL AUTHORING VIEW | ALL SOURCE OBJECTS";
    const float background[4] = {.045f, .06f, .09f, .9f}, normal[4] = {.9f, .94f, 1, 1},
                warning[4] = {1, .63f, .12f, 1};
    float titleWidth = 0;
    BUI_text_measure(nullptr, 0, 13, title.c_str(), int(title.size()), &titleWidth);
    BUI_raster_fill_rect(raster, float(rect[0] + 6), float(rect[1] + 6),
                         std::max(0.f, std::min(float(rect[2] - 12), titleWidth + 12)), 23, background);
    BUI_raster_text(raster, float(rect[0] + 12), float(rect[1] + 22), title.c_str(), int(title.size()), 13,
                    stale ? warning : normal);
    // The primary scene camera is the only camera exposed by the generic host
    // API.
    if (!streamOverlays_ || viewId != 0)
        return;
    const auto& scene = engine_.GetActiveScene();
    if (!scene.cameraId || *scene.cameraId >= scene.cameras.size() || !scene.cameras[*scene.cameraId])
        return;
    const auto camera = *scene.cameraId;
    const auto vp = ComposeProjectionMatrix(*scene.cameras[camera], float(rect[2]) / float(rect[3])) *
                    ComposeViewMatrix(scene.transforms[camera]);
    const auto label = [&](const Json& row, const std::string& kind)
    {
        float lo[3], hi[3];
        if (!ReadStreamBounds(row, lo, hi))
            return;
        const auto clip = vp * glm::vec4((lo[0] + hi[0]) * .5f, (lo[1] + hi[1]) * .5f, (lo[2] + hi[2]) * .5f, 1);
        if (clip.w <= 0)
            return;
        const float x = (clip.x / clip.w + 1) * .5f * rect[2], y = (clip.y / clip.w + 1) * .5f * rect[3];
        if (x < 0 || y < 0 || x >= rect[2] || y >= rect[3])
            return;
        const auto id = StreamText(row, "id"), text = kind + ": " + id;
        float width = 0;
        BUI_text_measure(nullptr, 0, 13, text.c_str(), int(text.size()), &width);
        const float blue[4] = {.53f, .73f, 1, 1}, orange[4] = {1, .59f, .2f, 1};
        BUI_raster_fill_rect(raster, rect[0] + x - 3, rect[1] + y - 2, width + 6, 20, background);
        BUI_raster_text(raster, rect[0] + x, rect[1] + y + 13, text.c_str(), int(text.size()), 13,
                        kind == "gate" ? orange : blue);
        hits.push_back({kind, id, x - 3, y - 2, width + 6, 20});
    };
    if (streamDraft_.is_object() && streamDraft_.contains("regions") && streamDraft_.at("regions").is_array())
        for (const auto& row : streamDraft_.at("regions"))
            if (StreamRegion(row))
                label(row, "region");
    if (streamDraft_.is_object() && streamDraft_.contains("transitions") && streamDraft_.at("transitions").is_array())
        for (const auto& row : streamDraft_.at("transitions"))
            if (StreamRegion(row))
                label(row, "gate");
}
bool NativeStreamViewportEvent(uint32_t viewId, BKNode*, const BKCustomEvent& event)
{
    if (event.type != BK_CUSTOM_PRESS || event.button != 1 || !streamOverlays_ || !NativeStreamEditable())
        return false;
    const auto found = nativeStreamHits_.find(viewId);
    if (found == nativeStreamHits_.end())
        return false;
    for (auto it = found->second.rbegin(); it != found->second.rend(); ++it)
        if (event.x >= it->x && event.y >= it->y && event.x < it->x + it->width && event.y < it->y + it->height)
        {
            const auto kind = it->kind, id = it->id;
            Defer(
                [this, kind, id]
                {
                    SelectStreamRow(kind, id);
                    ShowPanel("Streaming");
                    RebuildNativeUi();
                });
            return true;
        }
    return false;
}
