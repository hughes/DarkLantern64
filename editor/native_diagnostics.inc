std::map<std::string, Json> nativeDiagnosticSnapshots_;
uint64_t nativeDiagnosticFrame_ = ~uint64_t(0);
Json nativeInputDraft_ = {{"forward", 0.0}, {"strafe", 0.0}, {"turn", 0.0},    {"look", 0.0},     {"crouch", false},
                          {"jump", false},  {"use", false},  {"noise", false}, {"restart", false}};
int nativeStepTicks_ = 1;

const Json& NativeDiagnosticSnapshot(const std::string& kind)
{
    if (nativeDiagnosticFrame_ != frame_)
    {
        nativeDiagnosticSnapshots_.clear();
        nativeDiagnosticFrame_ = frame_;
    }
    auto found = nativeDiagnosticSnapshots_.find(kind);
    if (found != nativeDiagnosticSnapshots_.end())
        return found->second;
    Json value;
    if (kind == "native")
        value = NativeState();
    else if (kind == "render")
        value = RenderDiagnostics();
    else if (kind == "status")
        value = ProjectStatusState();
    else if (kind == "audio")
        value = AudioState();
    else if (kind == "preview")
        value = StreamPreviewState();
    return nativeDiagnosticSnapshots_.emplace(kind, std::move(value)).first->second;
}
static void NativeReadableFields(std::ostringstream& text, const Json& value, const std::string& indent = {})
{
    if (value.is_object())
    {
        if (value.empty())
            text << indent << "No fields available.\n";
        for (const auto& [key, row] : value.items())
        {
            text << indent << StatusLabel(key) << ": ";
            if (row.is_structured())
            {
                text << '\n';
                NativeReadableFields(text, row, indent + "  ");
            }
            else if (row.is_null())
                text << "unknown / unavailable\n";
            else if (row.is_string())
                text << (row.get_ref<const std::string&>().empty() ? "(none)" : row.get_ref<const std::string&>())
                     << '\n';
            else
                text << row.dump() << '\n';
        }
    }
    else if (value.is_array())
    {
        if (value.empty())
            text << indent << "None.\n";
        for (size_t index = 0; index < value.size(); ++index)
        {
            const auto& row = value[index];
            if (row.is_object())
                text << indent
                     << StatusText(row, "label",
                                   StatusText(row, "id", std::string("Item ") + std::to_string(index + 1)))
                     << ":\n";
            else
                text << indent << std::to_string(index + 1) << ": ";
            if (row.is_structured())
                NativeReadableFields(text, row, indent + "  ");
            else if (row.is_string())
                text << row.get_ref<const std::string&>() << '\n';
            else if (row.is_null())
                text << "unknown / unavailable\n";
            else
                text << row.dump() << '\n';
        }
    }
    else if (value.is_string())
        text << indent << value.get_ref<const std::string&>() << '\n';
    else
        text << indent << (value.is_null() ? std::string("Unknown / unavailable") : value.dump()) << '\n';
}
static std::string NativeReadable(const Json& value)
{
    std::ostringstream text;
    NativeReadableFields(text, value);
    return text.str();
}
void NativeDetailSection(BKNode* parent, const std::string& label, std::function<Json()> get, bool open = false)
{
    auto* section = nativeUi_.Section(parent, label, open);
    nativeUi_.Text(section, [get = std::move(get)] { return NativeReadable(get()); });
}
void NativeWitnessLink(BKNode* parent, const std::string& kind, const std::string& id, const std::string& package = {})
{
    nativeUi_.Button(
        parent, StatusLabel(kind) + ": " + id,
        [this, kind, id, package]
        {
            Json args = {{"kind", kind}, {"id", id}};
            if (!package.empty() && kind == "group")
                args["expected_package_sha256"] = package;
            SelectResourceWitness(args);
            RebuildNativeUi();
        },
        [this, kind, id, package]
        {
            if (engine_.IsPlaying() || Busy())
                return false;
            if (kind == "object")
                return Entity(id) != nullptr;
            if (kind == "group")
            {
                const auto& diagnostics = NativeDiagnosticSnapshot("render");
                if (diagnostics.value("cooked_stale", true))
                    return false;
                const auto policy = diagnostics.value("cooked_renderer_diagnostics", Json());
                return package.empty() ||
                       (policy.is_object() &&
                        policy.value("identity", Json::object()).value("package_sha256", std::string()) == package);
            }
            return NativeStreamRow(kind == "transition" ? "gate" : "region", id) != nullptr;
        });
}
void NativeBuildWitness(BKNode* parent, const Json& witness, bool current, const std::string& package)
{
    const auto anchor = witness.value("anchor", std::string());
    if (!anchor.empty())
        NativeWitnessLink(parent, "region", anchor);
    for (const auto& id : witness.value("gates", Json::array()))
        if (id.is_string())
            NativeWitnessLink(parent, "transition", id.get<std::string>());
    auto* sources = nativeUi_.Section(parent, "Contributing regions, groups and objects", false);
    for (const auto& id : witness.value("source_regions", Json::array()))
        if (id.is_string())
            NativeWitnessLink(sources, "region", id.get<std::string>());
    for (const auto& group : witness.value("groups", Json::array()))
        if (group.is_object())
        {
            const auto id = group.value("id", std::string());
            auto* body = nativeUi_.Section(sources, "Group " + id, false);
            if (current)
                NativeWitnessLink(body, "group", id, package);
            else
                nativeUi_.Label(body, "Group witness is stale; refresh before selecting contributors.");
            nativeUi_.Label(body, std::to_string(group.value("triangles", 0u)) + " static triangles");
            for (const auto& object : group.value("source_entity_ids", Json::array()))
                if (object.is_string())
                    NativeWitnessLink(body, "object", object.get<std::string>());
        }
    for (const auto& object : witness.value("contributors", Json::array()))
        if (object.is_object() && object.contains("id") && object.at("id").is_string())
            NativeWitnessLink(sources, "object", object.at("id").get<std::string>());
}
void NativeBuildRenderDiagnostics(BKNode* parent)
{
    const auto state = RenderDiagnostics();
    const bool current = !state.value("cooked_stale", true);
    auto* section = nativeUi_.Section(parent, "Rendering paths and resource witnesses");
    nativeUi_.Text(section,
                   [this] { return NativeDiagnosticSnapshot("render").value("immediate_notice", std::string()); });
    nativeUi_.Text(section,
                   [this]
                   {
                       return NativeDiagnosticSnapshot("render").value("cooked_stale", true)
                                  ? std::string("STALE: draft or dependency changed. Refresh "
                                                "before relying on counts.")
                                  : std::string("Current cooked draft prediction");
                   });
    nativeUi_.Button(
        section, "Refresh draft diagnostics",
        [this]
        {
            RefreshDraft();
            RebuildNativeUi();
        },
        [this] { return NativeStreamEditable(); });
    for (const auto& id : state.value("draft_door_ids", Json::array()))
        if (id.is_string())
            NativeWitnessLink(section, "object", id.get<std::string>());
    NativeDetailSection(section, "Cooked lighting paths", [this]
                        { return NativeDiagnosticSnapshot("render").value("cooked_renderer_diagnostics", Json()); });
    const auto capacity = state.value("capacity_diagnostics", Json());
    if (capacity.is_object())
    {
        auto* working = nativeUi_.Section(section, "Working-set capacities", false);
        nativeUi_.Label(working, capacity.value("valid", false)
                                     ? "Within reported adapter caps; total runtime fit remains "
                                       "separate."
                                     : "Target capacity failure. Invalid drafts remain editable.");
        const auto policy = state.value("cooked_renderer_diagnostics", Json());
        const auto package = policy.is_object()
                                 ? policy.value("identity", Json::object()).value("package_sha256", std::string())
                                 : std::string();
        for (const auto& failure : capacity.value("failures", Json::array()))
        {
            auto* body =
                nativeUi_.Section(working, "Failure: " + failure.value("metric", std::string("capacity")), false);
            nativeUi_.Label(body, "Usage " + StatusText(failure, "usage") + " / " + StatusText(failure, "cap") + ". " +
                                      failure.value("message", std::string()));
            NativeBuildWitness(body, failure, current, package);
        }
        const auto maxima = capacity.value("maxima", Json::object());
        if (maxima.is_object())
            for (const auto& [metric, row] : maxima.items())
            {
                auto* body = nativeUi_.Section(working,
                                               StatusLabel(metric) + ": " + StatusText(row, "usage") + " / " +
                                                   StatusText(row, "cap", "unknown / uncapped"),
                                               false);
                for (const auto& witness : row.value("witnesses", Json::array()))
                    NativeBuildWitness(body, witness, current, package);
            }
    }
    NativeDetailSection(section, "Storage and memory estimates",
                        [this] { return NativeDiagnosticSnapshot("render").value("memory", Json()); });
    nativeUi_.Label(section, "Embedded RGBA is part of package storage. Host worker "
                             "caches are excluded from target totals. Estimates do not "
                             "certify total RDRAM or frame time.");
    NativeDetailSection(section, "Published runtime preview policy",
                        [this] { return NativeDiagnosticSnapshot("preview").value("renderer_runtime", Json()); });
    auto* saved = nativeUi_.Section(section, "Saved ROM identity and paths", false);
    nativeUi_.Button(
        saved, "Refresh saved ROM report",
        [this]
        {
            RefreshStreamCookReport();
            CheckDiagnosticDependencies(true);
            RebuildNativeUi();
        },
        [this] { return !Busy(); });
    nativeUi_.Text(
        saved,
        [this]
        {
            return NativeDiagnosticSnapshot("render").value("saved_rom", Json::object()).value("current", false)
                       ? std::string("Current saved-source ROM build")
                       : std::string("Unavailable or stale: build the current saved "
                                     "source for exact ROM paths.");
        });
    nativeUi_.Text(saved, [this]
                   { return NativeReadable(NativeDiagnosticSnapshot("render").value("saved_rom", Json::object())); });
    nativeUi_.Label(saved, "Measured heap and timing come from runtime inspection and "
                           "performance evidence. They overlap estimates and must not "
                           "be added to the known-array subtotal.");
}
void NativeBuildProjectStatus(BKNode* parent)
{
    if (!projectStatusVisible_)
    {
        projectStatusVisible_ = true;
        if (!projectStatusJob_.valid())
            Defer(
                [this]
                {
                    if (!projectStatusJob_.valid())
                        RefreshProjectStatus();
                });
    }
    nativeUi_.Button(
        parent, "Refresh status",
        [this]
        {
            if (!projectStatusJob_.valid())
                RefreshProjectStatus();
        },
        [this] { return !projectStatusJob_.valid(); });
    nativeUi_.Text(parent,
                   [this]
                   {
                       return projectStatusJob_.valid()
                                  ? std::string("Checking project asynchronously...")
                                  : std::string("Read-only snapshot; Refresh also checks external "
                                                "changes.");
                   });
    nativeUi_.Text(
        parent,
        [this] { return projectStatusError_.empty() ? std::string() : "Status unavailable: " + projectStatusError_; });
    nativeUi_.Text(parent,
                   [this]
                   {
                       return projectStatusDraftStale_ ? std::string("Active draft changed after collection. Refresh "
                                                                     "to check it.")
                                                       : std::string();
                   });
    nativeUi_.Text(parent,
                   [this]
                   {
                       const auto& state = NativeDiagnosticSnapshot("status");
                       return "Collected: " + StatusText(state, "generated_at_utc");
                   });
    nativeUi_.Text(parent,
                   [this]
                   {
                       const auto collection = NativeDiagnosticSnapshot("status").value("collection", Json::object());
                       return collection.contains("consistent") && collection.at("consistent").is_boolean() &&
                                      !collection.at("consistent").get<bool>()
                                  ? std::string("Files changed during collection. Refresh for a "
                                                "consistent snapshot.")
                                  : std::string();
                   });
    NativeDetailSection(
        parent, "Checkout and draft identities",
        [this]
        {
            const auto& state = NativeDiagnosticSnapshot("status");
            return Json{{"checkout", state.value("checkout", Json::object())},
                        {"draft", state.value("draft", Json::object())},
                        {"editor_observation", state.value("editor_observation", Json::object())}};
        },
        true);
    NativeDetailSection(parent, "Scenes, cooks and ROM artifacts",
                        [this] { return NativeDiagnosticSnapshot("status").value("scenes", Json::array()); });
    NativeDetailSection(parent, "Reports",
                        [this] { return NativeDiagnosticSnapshot("status").value("reports", Json::array()); });
    NativeDetailSection(parent, "Sessions and ownership",
                        [this] { return NativeDiagnosticSnapshot("status").value("sessions", Json::array()); });
    NativeDetailSection(parent, "Environment and setup actions",
                        [this] { return NativeDiagnosticSnapshot("status").value("environment", Json::object()); });
    NativeDetailSection(parent, "Capabilities and limits",
                        [this] { return NativeDiagnosticSnapshot("status").value("capabilities", Json::object()); });
    NativeDetailSection(parent, "Known failures and unavailable data",
                        [this] { return NativeDiagnosticSnapshot("status").value("summary", Json::object()); });
}
void NativeAudioNumber(BKNode* parent, const std::string& group, const std::string& field, const std::string& label,
                       bool kib = false, double minimum = 0, double maximum = 8388608, double step = 1)
{
    auto* node = nativeUi_.Number(
        parent, label,
        [this, group, field, kib]
        {
            const auto object = audioDraft_.value(group, Json());
            return object.is_object() && object.contains(field) && object.at(field).is_number()
                       ? object.at(field).get<double>() / (kib ? 1024 : 1)
                       : 0.;
        },
        [this, group, field, kib](double value)
        {
            if (!std::isfinite(value))
                throw std::runtime_error("Audio assumptions must be finite");
            const auto integer = static_cast<int64_t>(std::llround(value * (kib ? 1024 : 1)));
            PatchAudio(audioDraft_, {{group, {{field, integer}}}});
        },
        minimum, maximum, step, kib ? 2 : 0);
    nativeUi_.Enabled(node,
                      [this, group]
                      {
                          return !Busy() && (group != "budget" ||
                                             (audioDraft_.contains("budget") && !audioDraft_.at("budget").is_null()));
                      });
}
Json NativeAudioReportField(const char* key, const Json& fallback) const
{
    if (!audioReport_.is_object())
        return fallback;
    const auto found = audioReport_.find(key);
    return found != audioReport_.end() && found->type() == fallback.type() ? *found : fallback;
}
void NativeBuildAudio(BKNode* parent)
{
    nativeUi_.Label(parent, "PLANNING ONLY: no runtime measurements.");
    nativeUi_.Label(parent, "The 256 KiB starting envelope is illustrative. RAM "
                            "totals include retained pools, overlap and explicit "
                            "allowances. ROM storage is separate.");
    std::vector<std::pair<std::string, std::string>> scenarios;
    for (const auto& item : NativeAudioReportField("scenarios", Json::array()))
        if (item.is_object())
        {
            const auto id = item.value("id", std::string());
            scenarios.emplace_back(id, item.value("label", id));
        }
    nativeUi_.Choice(
        parent, "Scenario", scenarios, [this] { return audioScenario_; },
        [this](const std::string& value) { audioScenario_ = value; });
    nativeUi_.Text(parent,
                   [this]
                   {
                       for (const auto& item : NativeAudioReportField("scenarios", Json::array()))
                           if (item.value("id", std::string()) == audioScenario_)
                           {
                               std::ostringstream text;
                               const double total = item.value("total_ram_bytes", 0.0);
                               const auto budget = item.value("budget_bytes", Json());
                               text << "RAM estimate " << total / 1024 << " KiB";
                               if (budget.is_number())
                                   text << "; illustrative envelope " << budget.get<double>() / 1024
                                        << " KiB; remaining " << (budget.get<double>() - total) / 1024 << " KiB";
                               else
                                   text << "; no RAM envelope assigned";
                               text << "\nMixer channels " << item.value("mixer_channels", 0) << ". Estimate state: "
                                    << item.value("conditional_budget_state",
                                                  item.value("budget_status", std::string("unverified")))
                                    << ". Positive headroom does not establish runtime fit.";
                               return text.str();
                           }
                       return std::string("No estimate available. Recalculate a saved planning manifest.");
                   });
    NativeDetailSection(parent, "RAM components, coverage and unmeasured costs",
                        [this]
                        {
                            for (const auto& item : NativeAudioReportField("scenarios", Json::array()))
                                if (item.value("id", std::string()) == audioScenario_)
                                    return item;
                            return Json();
                        });
    NativeDetailSection(parent, "ROM storage and peak estimate",
                        [this] { return NativeAudioReportField("summary", Json::object()); });
    auto* draft = nativeUi_.Section(parent, "Adjust planning assumptions", false);
    if (audioDraft_.is_object() && !audioDraft_.empty())
    {
        NativeAudioNumber(draft, "output", "sample_rate_hz", "Output rate (Hz)", false, 1, 192000, 1000);
        NativeAudioNumber(draft, "output", "buffer_frames", "Stereo frames per buffer");
        NativeAudioNumber(draft, "output", "buffer_count", "Output buffer count");
        nativeUi_.Text(draft,
                       [this]
                       {
                           const auto output = audioDraft_.value("output", Json::object());
                           const double rate = output.value("sample_rate_hz", 0.0),
                                        frames = output.value("buffer_frames", 0.0),
                                        count = output.value("buffer_count", 0.0);
                           if (rate <= 0)
                               return std::string("Set a positive output rate to calculate buffer duration.");
                           std::ostringstream text;
                           text << "Buffer duration " << 1000 * frames / rate << " ms; allocated capacity "
                                << 1000 * frames * count / rate << " ms.";
                           return text.str();
                       });
        nativeUi_.Label(draft, "With fixed frames, output Hz changes duration rather than bytes. Base "
                               "stereo payload is frames x 4 x count; report padding and alignment "
                               "are additional. Actual latency needs measurement.");
        auto* budget = nativeUi_.Toggle(
            draft, "Assign illustrative RAM envelope",
            [this] { return audioDraft_.contains("budget") && !audioDraft_.at("budget").is_null(); }, [this](bool value)
            { PatchAudio(audioDraft_, {{"budget", value ? Json{{"ram_bytes", 262144}} : Json(nullptr)}}); });
        nativeUi_.Enabled(budget, [this] { return !Busy(); });
        NativeAudioNumber(draft, "budget", "ram_bytes", "Illustrative RAM envelope (KiB)", true, 0, 8192, .25);
        NativeAudioNumber(draft, "buffer_pool", "decoded_bytes", "Retained decoded pool (KiB)", true, 0, 8192, .25);
        NativeAudioNumber(draft, "buffer_pool", "decoder_workspace_bytes", "Retained decoder workspace (KiB)", true, 0,
                          8192, .25);
        NativeAudioNumber(draft, "buffer_pool", "channel_capacity", "Provisioned mixer channels");
        for (const auto& [field, label] :
             std::vector<std::pair<std::string, std::string>>{{"runtime_bytes", "Runtime metadata (KiB)"},
                                                              {"allocator_bytes", "Allocator allowance (KiB)"},
                                                              {"unmeasured_bytes", "Unmeasured costs (KiB)"},
                                                              {"reserve_bytes", "Reserve (KiB)"}})
            NativeAudioNumber(draft, "allowances", field, label, true, 0, 8192, .25);
        nativeUi_.Label(draft, "Output rate does not resize authored voice windows. Pools "
                               "are explicit assumptions. Apply saves the planning "
                               "manifest and changes no runtime allocation.");
        auto* actions = nativeUi_.Row(draft);
        nativeUi_.Button(
            actions, "Apply + Recalculate",
            [this]
            {
                try
                {
                    RecalculateAudio(audioDraft_, true);
                    RebuildNativeUi();
                }
                catch (const std::exception& error)
                {
                    audioStatus_ = error.what();
                }
            },
            [this] { return !Busy(); });
        nativeUi_.Button(
            actions, "Discard draft",
            [this]
            {
                audioDraft_ = audioConfig_;
                RebuildNativeUi();
            },
            [this] { return !Busy(); });
        nativeUi_.Text(draft,
                       [this]
                       {
                           return audioDraft_ != audioConfig_
                                      ? std::string("Unapplied planning changes")
                                      : std::string("Planning assumptions match the saved plan.");
                       });
    }
    else
        nativeUi_.Label(draft, "Audio planning manifest is missing.");
    nativeUi_.Button(
        parent, "Recalculate saved plan",
        [this]
        {
            try
            {
                RecalculateAudio(ReadJson(root_ / "content/audio_budget.json"), false);
                RebuildNativeUi();
            }
            catch (const std::exception& error)
            {
                audioStatus_ = error.what();
            }
        },
        [this] { return !Busy() && audioDraft_ == audioConfig_; });
    nativeUi_.Text(parent, [this] { return audioStatus_; });
}
void NativeBuildPlayInspector(BKNode* parent)
{
    if (!engine_.IsPlaying())
        nativeUi_.Button(
            parent, "Start paused",
            [this] { NativeCommand("start_play", {{"start_preset", testStart_}, {"paused", true}}); },
            [this] { return NativeStreamEditable(); });
    else
    {
        auto* controls = nativeUi_.Row(parent);
        nativeUi_.Button(
            controls, engine_.IsPlayPaused() ? "Resume" : "Pause",
            [this] { NativeCommand("pause_play", {{"paused", !engine_.IsPlayPaused()}}); },
            [this] { return native_ && engine_.IsPlaying(); });
        nativeUi_.Button(
            controls, "Stop", [this] { NativeCommand("stop_play", Json::object()); },
            [this] { return engine_.IsPlaying(); });
        nativeUi_.Button(
            controls, "Restart", [this] { NativeCommand("restart_play", Json::object()); },
            [this] { return native_ && engine_.IsPlaying(); });
    }
    nativeUi_.Number(
        parent, "Step ticks", [this] { return double(nativeStepTicks_); },
        [this](double value) { nativeStepTicks_ = int(std::llround(value)); }, 1, 600, 1, 0);
    nativeUi_.Button(
        parent, "Step simulation", [this] { NativeCommand("step_play", {{"ticks", nativeStepTicks_}}); },
        [this] { return native_ && engine_.IsPlaying() && engine_.IsPlayPaused(); });
    nativeUi_.Toggle(
        parent, "Collision proxies", [this] { return debugCollision_; },
        [this](bool value) { NativeCommand("set_play_debug", {{"collision", value}}); });
    nativeUi_.Toggle(
        parent, "Guard sight", [this] { return debugSight_; },
        [this](bool value) { NativeCommand("set_play_debug", {{"sight", value}}); });
    auto* error = nativeUi_.Text(parent, [this] { return nativeError_; });
    nativeUi_.Visible(error, [this] { return !nativeError_.empty(); });
    if (!engine_.IsPlaying())
        nativeUi_.Label(parent, "Start Play to inspect the shared simulation.");
    NativeDetailSection(
        parent, "Simulation, player and recording state",
        [this]
        {
            Json state = NativeDiagnosticSnapshot("native");
            for (const char* key :
                 {"stream", "streaming", "renderer_runtime", "enemies", "objects", "events", "systems"})
                state.erase(key);
            return state;
        },
        true);
    NativeDetailSection(parent, "Stream coordinator and residency",
                        [this] { return NativeDiagnosticSnapshot("native").value("stream", Json()); });
    NativeDetailSection(parent, "Streaming declaration and validation",
                        [this] { return NativeDiagnosticSnapshot("native").value("streaming", Json()); });
    NativeDetailSection(parent, "Registered play systems",
                        [this] { return NativeDiagnosticSnapshot("native").value("systems", Json::array()); });
    NativeDetailSection(parent, "Guard perception and behavior",
                        [this] { return NativeDiagnosticSnapshot("native").value("enemies", Json::array()); });
    NativeDetailSection(parent, "Interaction and objective state",
                        [this] { return NativeDiagnosticSnapshot("native").value("objects", Json::array()); });
    NativeDetailSection(parent, "Current behavior events",
                        [this] { return NativeDiagnosticSnapshot("native").value("events", Json::array()); });
    NativeDetailSection(parent, "Recent behavior events",
                        [this]
                        {
                            Json rows = Json::array();
                            if (native_)
                                for (auto it = native_->trace.rbegin();
                                     it != native_->trace.rend() && it - native_->trace.rbegin() < 30; ++it)
                                    rows.push_back(*it);
                            return rows;
                        });
    NativeDetailSection(parent, "Published renderer policy and identity",
                        [this] { return NativeDiagnosticSnapshot("native").value("renderer_runtime", Json()); });
    auto* input = nativeUi_.Section(parent, "Bounded replay input", false);
    nativeUi_.Label(input, "Apply overrides live keyboard controls until live input is restored. "
                           "Pulse actions are consumed by the next simulation tick.");
    for (const std::string field : {"forward", "strafe", "turn", "look"})
        nativeUi_.Number(
            input, StatusLabel(field), [this, field] { return nativeInputDraft_.value(field, 0.0); },
            [this, field](double value) { nativeInputDraft_[field] = value; }, -1, 1, .1, 2);
    for (const std::string field : {"crouch", "jump", "use", "noise", "restart"})
        nativeUi_.Toggle(
            input, StatusLabel(field), [this, field] { return nativeInputDraft_.value(field, false); },
            [this, field](bool value) { nativeInputDraft_[field] = value; });
    nativeUi_.Button(
        input, "Apply input override",
        [this] { NativeCommand("set_play_input", {{"input", nativeInputDraft_}, {"override", true}}); },
        [this] { return native_ && engine_.IsPlaying(); });
    nativeUi_.Button(
        input, "Restore live input",
        [this] { NativeCommand("set_play_input", {{"input", Json::object()}, {"override", false}}); },
        [this] { return native_ && engine_.IsPlaying(); });
    nativeUi_.Button(
        input, "Export recorded replay",
        [this]
        {
            const auto result = NativeCommand("export_replay", Json::object());
            status_ = "Replay exported to " + result.at("path").get<std::string>();
        },
        [this] { return native_ != nullptr; });
    nativeUi_.Button(
        input, "Replay latest recording", [this] { NativeCommand("replay_play", Json::object()); },
        [this]
        {
            return native_ && engine_.IsPlaying() && engine_.IsPlayPaused() &&
                   fs::exists(queue_ / "replays/latest.json");
        });
}
void BuildNativeDiagnostics()
{
    if (auto* panel = NativePanel("Build & Diagnostics"))
    {
        auto* actions = nativeUi_.Row(panel);
        nativeUi_.Button(
            actions, "Save + Cook",
            [this]
            {
                Save(false);
                RebuildNativeUi();
            },
            [this] { return NativeStreamEditable(); });
        nativeUi_.Button(actions, "Build ROM", [this] { Save(true); }, [this] { return NativeStreamEditable(); });
        nativeUi_.Button(
            actions, "Build + launch level", [this] { Save(true, {}, "level"); },
            [this] { return NativeStreamEditable(); });
        nativeUi_.Button(
            actions, "Build + launch game menu", [this] { Save(true, {}, "menu"); },
            [this] { return NativeStreamEditable(); });
        std::vector<std::pair<std::string, std::string>> starts{{"default", "Default spawn"}};
        for (const auto& start : document_.value("test_starts", Json::array()))
            if (start.is_object() && start.contains("id") && start.at("id").is_string())
            {
                const auto id = start.at("id").get<std::string>();
                starts.emplace_back(id, start.value("label", id));
            }
        nativeUi_.Choice(
            panel, "Test start", starts, [this] { return testStart_; },
            [this](const std::string& value) { testStart_ = value; });
        NativeBuildPerformance(panel);
        nativeUi_.Button(panel,"Remove selected test start",[this]{ DeleteTestStart(testStart_); },
            [this]{ return NativeStreamEditable() && ResidentPerformanceAvailable() && testStart_!="default"; });
        nativeUi_.Button(panel, "Restore workspace",
                         [this]
                         {
                             ResetWorkspace();
                             RebuildNativeUi();
                         });
        nativeUi_.Text(panel,
                       [this]
                       {
                           return (Busy()   ? std::string("Working... ")
                                   : dirty_ ? std::string("Unsaved changes. ")
                                            : std::string("Saved. ")) +
                                  status_;
                       });
        nativeUi_.Text(panel, [this] { return "Level: " + source_.filename().string(); });
        nativeUi_.Text(panel,
                       [this]
                       {
                           const auto counts = report_.value("counts", Json::object());
                           std::ostringstream text;
                           text << "Measured cook " << report_.value("elapsed_ms", 0.0) << " ms; source models "
                                << counts.value("models", 0) << "; triangles "
                                << counts.value("instanced_triangles", 0);
                           return text.str();
                       });
        NativeBuildRenderDiagnostics(panel);
        auto* compiler = nativeUi_.Section(panel, "Last compiler log", false);
        nativeUi_.Text(compiler, [this] { return Tail(queue_ / "compiler.log"); });
        auto* rom = nativeUi_.Section(panel, "Last ROM build log", false);
        nativeUi_.Text(rom, [this] { return Tail(queue_ / "rom-build.log"); });
    }
    if (auto* panel = NativePanel("Project Status"))
        NativeBuildProjectStatus(panel);
    if (auto* panel = NativePanel("Audio Memory"))
        NativeBuildAudio(panel);
    if (auto* panel = NativePanel("Play Inspector"))
        NativeBuildPlayInspector(panel);
    if (auto* panel = NativePanel("Controls"))
    {
        auto* edit = nativeUi_.Section(panel, "Editing");
        nativeUi_.Label(edit, "Ctrl+S: Save + Cook\nCtrl+Z / Ctrl+Y: Undo / "
                              "Redo\nObjects and viewport picks share canonical "
                              "selection.\nChoose tools with each area's top-left selector.\n"
                              "Drag an area corner inward to split, outward to join.\n"
                              "Right-click a divider for split and join commands.");
        auto* play = nativeUi_.Section(panel, "Native Play");
        nativeUi_.Label(play, "WASD: move\nMouse / arrows: look\nZ: crouch; Space: jump\nE: "
                              "interact; N: noise\nR: restart\nPause, step, restart and stop "
                              "are available in Play Inspector and the native header.");
        nativeUi_.Label(play, "Desktop preview verifies shared behavior. ROM inspection remains the "
                              "reference for console rendering, timing and hardware behavior.");
    }
}
