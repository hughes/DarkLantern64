// Resident level diagnostics. Ares timings belong to immutable saved inputs.
// Viewport density and the live placement counters are estimates only.
bool benchmarkAfterSave_ = false, benchmarkRunning_ = false, benchmarkAll_ = true;
bool benchmarkCurrent_ = false;
std::future<bool> benchmarkCheck_;
std::string performanceOverlay_ = "off", benchmarkPreset_;
fs::path benchmarkOutput_;
Json benchmark_ = Json::object();
std::chrono::steady_clock::time_point benchmarkChecked_{};

bool ResidentPerformanceAvailable() const
{
    return streamDraft_.is_null() && document_.contains("entities") && !document_.contains("authoring_profile");
}
void SetPerformanceOverlay(const Json& args)
{
    const auto mode = args.value("mode", std::string("geometry"));
    if (mode != "geometry" && mode != "lights" && mode != "off")
        throw std::runtime_error("Choose geometry, lights or off");
    if (mode != "off" && args.value("enabled", true) && !ResidentPerformanceAvailable())
        throw std::runtime_error("Open a resident level to use the heatmap");
    performanceOverlay_ = args.value("enabled", true) ? mode : "off";
    RebuildNativeUi();
}
void TogglePerformanceOverlay(const std::string& mode)
{
    SetPerformanceOverlay({{"mode", performanceOverlay_ == mode ? "off" : mode}});
}
void BeginLevelBenchmark(bool all, const std::string& request = {})
{
    if (!NativeStreamEditable() || !ResidentPerformanceAvailable())
        throw std::runtime_error("Finish Play or the pending action and open a resident level to benchmark");
    if (NativePanelAvailable("Build & Diagnostics")) ShowPanel("Build & Diagnostics");
    benchmarkAll_ = all;
    benchmarkPreset_ = testStart_;
    if (dirty_)
    {
        Save(false, request);
        benchmarkAfterSave_ = true;
    }
    else
    {
        jobId_ = request;
        StartLevelBenchmark();
    }
}
void StartLevelBenchmark()
{
    const auto root = root_, source = source_, log = queue_ / "benchmark.log";
    const auto snapshot = sourceSnapshot_, preset = benchmarkAll_ ? std::string() : benchmarkPreset_;
    benchmarkOutput_ = root / "build/level-benchmarks" /
        (std::to_string(GetCurrentProcessId()) + "-" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    const auto output = benchmarkOutput_;
    benchmark_ = {{"level", source.filename().string()}, {"phase", "Preparing benchmark"}};
    benchmarkCheck_ = {};
    benchmarkChecked_ = {};
    benchmarkCurrent_ = false;
    status_ = "Building and measuring in Ares...";
    job_ = std::async(std::launch::async, [root, source, log, snapshot, preset, output]() -> JobResult
    {
        try
        {
            const auto hash = DlStreamPlay::FileSha256(source.string());
            if (ReadText(source) != snapshot)
                throw std::runtime_error("Level changed on disk. Reload before benchmarking.");
            std::vector<std::wstring> arguments{L"python", (root / "tools/benchmark_level.py").wstring(),
                L"--level", source.wstring(), L"--expected-source", fs::path(hash).wstring(), L"--output", output.wstring()};
            if (!preset.empty()) arguments.insert(arguments.end(), {L"--preset", fs::path(preset).wstring()});
            if (Run(root, arguments, log)) return {false, "Benchmark failed.\n" + Tail(log)};
            const auto result = ReadJson(output / "report.json");
            if (result.at("phase") != "Complete" || result.at("source_sha256").get<std::string>() != hash || result.at("runs").empty())
                throw std::runtime_error("Incomplete or mismatched Ares measurement");
            return {true, "Ares benchmark complete", result};
        }
        catch (const std::exception& error) { return {false, error.what()}; }
    });
    benchmarkRunning_ = true;
}
void FinishLevelBenchmark(const JobResult& result)
{
    benchmarkRunning_ = false;
    benchmarkChecked_ = {};
    benchmark_ = result.ok ? result.report : Json{{"level", source_.filename().string()},
        {"phase", "Failed"}, {"error", result.message}};
    status_ = result.message;
    if (result.ok) status_ += "   " + (benchmarkOutput_ / "report.json").string();
    Respond(jobId_, result.ok, {{"message", status_}, {"benchmark", benchmark_}});
    jobId_.clear();
    RebuildNativeUi();
}
bool BenchmarkForLevel() const
{
    return benchmark_.value("level", std::string()) == source_.filename().string();
}
bool BenchmarkMatches(bool force = false)
{
    if (!BenchmarkForLevel() || benchmarkAfterSave_) return false;
    const auto now = std::chrono::steady_clock::now();
    if (benchmarkRunning_)
    {
        if (force || now - benchmarkChecked_ > std::chrono::seconds(1))
        {
            benchmarkChecked_ = now;
            try { benchmark_ = ReadJson(benchmarkOutput_ / "report.json"); }
            catch (const std::exception&) { /* still starting */ }
        }
        return false;
    }
    if (dirty_ || benchmark_.at("phase") != "Complete") return false;
    if (benchmarkCheck_.valid() && (force || benchmarkCheck_.wait_for(std::chrono::seconds(0)) == std::future_status::ready))
        benchmarkCurrent_ = benchmarkCheck_.get();
    // Hash on a worker to keep the UI responsive. A queue inspection or
    // starting Play from this sample always gets a fresh synchronous result.
    if (!benchmarkCheck_.valid() && (force || now - benchmarkChecked_ > std::chrono::seconds(3)))
    {
        benchmarkChecked_ = now;
        const auto check = [root = root_, source = source_, snapshot = sourceSnapshot_,
            expected = benchmark_.at("source_sha256").get<std::string>(),
            assets = benchmark_.at("dependencies"), runtime = benchmark_.at("runtime_inputs")]
        {
            try
            {
                return DlStreamPlay::FileSha256(source.string()) == expected && ReadText(source) == snapshot
                    && DiagnosticFilesCurrent(root, source, assets) && DiagnosticFilesCurrent(root, source, runtime);
            }
            catch (const std::exception&) { return false; }
        };
        if (force) benchmarkCurrent_ = check();
        else benchmarkCheck_ = std::async(std::launch::async, check);
    }
    return benchmarkCurrent_;
}

Json DraftBudget() const
{
    if (!ResidentPerformanceAvailable()) return nullptr;
    const auto& limits = report_.at("limits");
    Json ranked = Json::array(), missing = Json::array();
    std::map<std::string, int> counts;
    std::map<std::string, bool> sides;
    for (const auto& material : ResolvedDefinitions("materials"))
        sides[material.at("id").get<std::string>()] = material.value("double_sided", true);
    struct ExtraPass { int instances = 0, triangles = 0, largest = 0; std::string example; };
    std::map<std::string, ExtraPass> extraPasses;
    int doors = 0, extraTriangles = 0;
    for (const auto& row : document_.at("entities"))
    {
        const std::string kind = row.at("kind");
        if (kind == "light") ++counts["lights"];
        if (kind == "guard") ++counts["enemies"];
        if (kind == "door") ++doors;
        if (!row.contains("model")) continue;
        ++counts["models"];
        const std::string mesh = row.at("model"), id = row.at("id");
        if (!report_.contains("mesh_budgets") || !report_.at("mesh_budgets").contains(mesh))
        {
            missing.push_back(id);
            continue;
        }
        const auto& cost = report_.at("mesh_budgets").at(mesh);
        const int triangles = cost.at("triangles");
        const std::string material = row.at("material");
        const auto side = sides.find(material);
        if (side == sides.end()) missing.push_back(id);
        // The base renderer issues separate front and back passes. Hardware
        // culling of a face cannot undo the cost of submitting that pass.
        const bool twoSided = side == sides.end() || side->second;
        if (twoSided)
        {
            auto& pass = extraPasses[material];
            ++pass.instances;
            pass.triangles += triangles;
            if (triangles > pass.largest) { pass.largest = triangles; pass.example = id; }
            extraTriangles += triangles;
        }
        counts["scene_vertices"] += cost.at("vertices").get<int>();
        counts["scene_triangles"] += triangles;
        ranked.push_back({{"id", id}, {"kind", kind}, {"mesh", mesh}, {"material", material},
                          {"double_sided", twoSided}, {"triangles", triangles},
                          {"max_submitted_triangles", twoSided ? 2*triangles : triangles}});
    }
    std::stable_sort(ranked.begin(), ranked.end(), [](const Json& a, const Json& b)
                     { return a.at("max_submitted_triangles") > b.at("max_submitted_triangles"); });
    Json passes = Json::array();
    for (const auto& [id, pass] : extraPasses)
        passes.push_back({{"id", id}, {"instances", pass.instances}, {"extra_triangles", pass.triangles},
                          {"largest_placement", pass.example}});
    std::stable_sort(passes.begin(), passes.end(), [](const Json& a, const Json& b)
                     { return a.at("extra_triangles") > b.at("extra_triangles"); });
    Json capacity = Json::object();
    for (const char* key : {"models", "scene_triangles", "scene_vertices", "lights", "enemies"})
        capacity[key] = {{"used", counts[key]}, {"max", limits.at(key)}};
    capacity["projectors"] = {{"used", document_.contains("projectors") ? document_.at("projectors").size() : 0},
                              {"max", 4}};
    return {{"basis", "Draft placements with last cooked mesh costs, before culling, excluding effects"},
            {"capacity", capacity}, {"missing", missing}, {"by_triangles", ranked},
            {"max_submitted_triangles", counts["scene_triangles"] + extraTriangles},
            {"backface_triangles", extraTriangles}, {"backfaces_by_material", passes},
            {"dynamic_doors", document_.contains("environment") && doors > 1}};
}
Json LevelPerformance()
{
    const bool matches = BenchmarkMatches(true);
    return {{"level", source_.filename().string()}, {"overlay", performanceOverlay_}, {"draft", DraftBudget()},
            {"running", benchmarkRunning_ || benchmarkAfterSave_}, {"matches_saved_inputs", matches},
            {"benchmark", BenchmarkForLevel() ? benchmark_ : Json(nullptr)}};
}

std::string BenchmarkSummary()
{
    if (benchmarkAfterSave_) return "Validating and saving...";
    if (!BenchmarkForLevel()) return "No Ares sample for this level.";
    const bool current = BenchmarkMatches();
    const std::string phase = benchmark_.at("phase");
    if (benchmarkRunning_ || phase != "Complete") return phase;
    std::ostringstream out;
    out << (current ? "Level, assets and runtime sources match"
        : benchmarkCheck_.valid() && !dirty_ ? "Checking sources..." : "STALE   Draft, assets or runtime changed");
    const auto& renderer = benchmark_.at("renderer");
    if (renderer.contains("display_width"))
        out << "\n" << renderer.at("display_width").get<int>() << "x" << renderer.at("display_height").get<int>()
            << "   " << renderer.at("display_bpp").get<int>() << "-bit"
            << (renderer.at("display_dedither") == true ? "   VI dedither" : "");
    out << "\n" << (renderer.at("scene_hybrid") == true || renderer.at("meridian_hybrid") == true ? "Hybrid" : "Tiny3D")
        << (renderer.at("hardware_aa") == true ? "   AA on" : "   AA off")
        << (renderer.at("scene_detail") == true || renderer.at("meridian_hybrid") == true ? "   Detail on" : "")
        << (renderer.at("scene_metals") == true ? "   Metals" : "")
        << (renderer.at("scene_projectors") == true ? "   Projectors" : "");
    out.precision(2);
    out << std::fixed;
    // Keep the worst start above the fold even on a level with many presets.
    for (bool first : {true, false})
    for (const auto& row : benchmark_.at("runs"))
    {
        const bool worst = row.at("start") == benchmark_.at("worst_start");
        if (first != worst) continue;
        out << "\n" << (worst ? "Worst   " : "") << row.at("start").get<std::string>();
        if (!row.at("terminal").is_null())
        {
            out << "   " << row.at("terminal").get<std::string>() << "   Excluded";
            continue;
        }
        const auto& work = row.at("work");
        const auto& video = row.at("video");
        out << "   " << video.at("presented_fps").get<double>() << " fps   " << video.at("repeats") << " repeats"
            << "\nWork   " << work.at("p95_ms").get<double>() << " ms p95   "
            << work.at("max_ms").get<double>() << " ms peak"
            << "\n" << work.at("over_budget_frames") << " / " << row.at("frames") << " above 16.67 ms";
        if (row.at("music_underruns").is_number() && row.at("music_underruns") > 0)
            out << "\nMusic underruns   " << row.at("music_underruns");
        if (!worst) continue;
        if (row.contains("workload") && row.at("workload").contains("triangles_max"))
            out << "\nSubmitted tris   " << row.at("workload").at("triangles_min")
                << " to " << row.at("workload").at("triangles_max");
        if (row.at("heap_peak_bytes").is_number())
            out << "\nSampled peak heap   " << row.at("heap_peak_bytes").get<int>() / 1024 << " KiB";
        const auto& slots = row.at("slots_ms");
        out << "\nMean ms   Lighting " << slots.at("lighting").get<double>()
            << "   Transforms " << slots.at("transforms").get<double>()
            << "\nTriangles " << slots.at("triangles").get<double>()
            << "   Gameplay " << slots.at("gameplay").get<double>()
            << "   Other " << slots.at("other").get<double>();
    }
    return out.str();
}
// Position the editor camera only. Keep the draft and heatmap active while
// inspecting a start. Native Play is required for the initial game state.
void ViewTestStart(const std::string& id)
{
    if (!NativeStreamEditable() || !scene_ || !scene_->cameraId || !scene_->cameras[*scene_->cameraId])
        throw std::runtime_error("Wait for the editor camera before framing a start");
    const bool spawn = id == "default";
    const Json* start = nullptr;
    const char* key = spawn ? "entities" : "test_starts";
    if (document_.contains(key))
        for (const auto& row : document_.at(key))
            if (spawn ? row.at("kind") == "spawn" : row.at("id").get<std::string>() == id)
            {
                start = &row;
                break;
            }
    if (!start) throw std::runtime_error("Choose a start in the current level");
    const auto& pose = spawn ? start->at("transform") : *start;
    const auto feet = Vector(pose.at("position"));
    const auto yaw = glm::radians(spawn ? Vector(pose.at("rotation")).y : pose.at("yaw").get<float>());
    const auto pitch = spawn ? 0.f : glm::radians(pose.at("pitch").get<float>());
    auto player = std::make_unique<DlGame>();
    player->player = {feet.x, feet.y, feet.z};
    player->crouched = !spawn && pose.value("crouched", false);
    const auto eye = dl_player_eye(player.get());
    const auto camera = *scene_->cameraId;
    auto& transform = scene_->transforms[camera];
    transform.position = {eye.x, eye.y, eye.z};
    transform.rotation = glm::angleAxis(yaw + glm::pi<float>(), glm::vec3(0,1,0)) *
                         glm::angleAxis(pitch, glm::vec3(1,0,0));
    scene_->cameras[camera]->orbitDistance = 5;
    status_ = "Editing from " + id + ". Play to inspect the initial game state.";
}
void NativeBuildPerformance(BKNode* panel)
{
    if (!ResidentPerformanceAvailable())
    {
        nativeUi_.Label(panel, "The Ares start benchmark requires a resident level. Check streaming budgets in the Streaming panel.");
        return;
    }
    nativeUi_.Button(panel, "View from test start", [this] { ViewTestStart(testStart_); },
                     [this] { return NativeStreamEditable() && scene_ && scene_->cameraId.has_value(); });
    auto* group = nativeUi_.Section(panel, "Performance   /   60 fps");
    auto* actions = nativeUi_.Row(group);
    nativeUi_.Button(actions, dirty_ ? "Save + benchmark level" : "Benchmark level",
        [this] { BeginLevelBenchmark(true); }, [this] { return NativeStreamEditable(); });
    nativeUi_.Button(actions, dirty_ ? "Save + test start" : "Test this start",
        [this] { BeginLevelBenchmark(false); }, [this] { return NativeStreamEditable(); });
    nativeUi_.Label(group, "Ares NTSC   8 MiB   Stationary starts, live gameplay.\nWork excludes display wait.");
    if (BenchmarkForLevel() && benchmark_.contains("worst_start") && benchmark_.at("worst_start").is_string())
        nativeUi_.Button(group, "Inspect worst start in paused Play", [this]
        {
            if (!BenchmarkMatches(true)) throw std::runtime_error("Run the benchmark again on the current level.");
            NativeCommand("start_play", {{"start_preset", benchmark_.at("worst_start")}, {"paused", true}});
        }, [this] { return NativeStreamEditable() && BenchmarkMatches(); });
    nativeUi_.Text(group, [this] { return BenchmarkSummary(); });
    nativeUi_.Choice(group, "Estimate", {{"off", "Off"}, {"geometry", "Geometry density"}, {"lights", "Light overlap"}},
        [this] { return performanceOverlay_; }, [this](const std::string& mode) { SetPerformanceOverlay({{"mode", mode}}); });
    const auto draft = DraftBudget();
    const auto& capacity = draft.at("capacity");
    std::ostringstream summary;
    summary << "Draft estimates   /   Last cooked meshes";
    for (const char* key : {"scene_triangles", "scene_vertices", "models", "lights", "enemies", "projectors"})
    {
        const auto& cap = capacity.at(key);
        const int used = cap.at("used"), limit = cap.at("max");
        summary << "\n" << StatusLabel(key) << "   " << used << " / " << limit;
        if (used > limit) summary << "   OVER by " << used - limit;
        else if (used * 10 >= limit * 9) summary << "   " << limit - used << " left";
    }
    summary << "\n\nBase submissions before culling and effects"
            << "\n" << capacity.at("scene_triangles").at("used") << " + " << draft.at("backface_triangles")
            << " backfaces = " << draft.at("max_submitted_triangles") << " tris";
    nativeUi_.Label(group, summary.str());
    if (!draft.at("missing").empty())
        nativeUi_.Label(group, "Incomplete geometry counts. Refresh the preview\nto include new meshes.");
    if (draft.at("dynamic_doors") == true)
        nativeUi_.Label(group, "Multiple doors disable baked lighting.\nCan fixed doors be static props?");
    const auto link = [this](BKNode* parent, const std::string& label, const std::string& id)
    {
        nativeUi_.Button(parent, label, [this, id]
        {
            SelectResourceWitness({{"kind", "object"}, {"id", id}});
            const auto& entity = *Entity(id);
            const auto& cost = report_.at("mesh_budgets").at(entity.at("model").get<std::string>());
            const auto matrix = ComposeModelMatrix(PreviewTransform(entity.at("transform")));
            const auto lo = Vector(cost.at("minimum")), hi = Vector(cost.at("maximum"));
            glm::vec3 lower(std::numeric_limits<float>::max()), upper(-std::numeric_limits<float>::max());
            for (int i = 0; i < 8; ++i)
            {
                const glm::vec3 p = matrix * glm::vec4(i&1 ? hi.x : lo.x, i&2 ? hi.y : lo.y, i&4 ? hi.z : lo.z, 1);
                lower = glm::min(lower, p);
                upper = glm::max(upper, p);
            }
            FocusDiagnosticBounds(lower, upper);
            RebuildNativeUi();
        }, [this] { return NativeStreamEditable(); });
    };
    if (!draft.at("backfaces_by_material").empty())
    {
        auto* extra = nativeUi_.Section(group, "Extra triangles by two-sided material");
        nativeUi_.Label(extra, "Select a material's largest placement.\nCheck winding in the ROM before disabling\nbackfaces on closed meshes.");
        for (const auto& row : draft.at("backfaces_by_material"))
            link(extra, "+" + row.at("extra_triangles").dump() + "   " + row.at("id").get<std::string>() +
                "   (" + row.at("instances").dump() + ")", row.at("largest_placement").get<std::string>());
    }
    auto* top = nativeUi_.Section(group, "Largest placements before culling");
    int n = 0;
    for (const auto& row : draft.at("by_triangles"))
    {
        if (++n > 5) break;
        const std::string id = row.at("id");
        link(top, row.at("max_submitted_triangles").dump() + " tris   " + id +
             (row.at("double_sided").get<bool>() ? "   (" + row.at("triangles").dump() + " x 2)" : ""), id);
    }
    nativeUi_.Label(top, "Split static meshes where walls hide them.\nCheck light overlap before adjusting reach.\nBenchmark after each change.");
}

// Project the current preview, including the sampled guard pose. Count projected
// triangle centres before occlusion, or sample light volumes at the nearest
// surface in each tile. Neither mode is a prediction of RSP or RDP time.
void NativePerformanceOverlay(uint32_t view, BuiRaster* raster, const int* rect)
{
    if (performanceOverlay_ == "off" || engine_.IsPlaying() || !ResidentPerformanceAvailable() ||
        !raster || !rect || rect[2] < 165 || rect[3] < 60 || !scene_ || scene_ != &engine_.GetActiveScene()) return;
    const auto selected = NativeViewportCamera(view);
    if (!selected) return;
    const auto& scene = *scene_;
    const auto& camera = *scene.cameras[*selected];
    const auto vp = ComposeProjectionMatrix(camera, float(rect[2]) / float(rect[3])) *
                    ComposeViewMatrix(scene.transforms[*selected]);
    constexpr int cols = 32, rows = 20;
    const bool lights = performanceOverlay_ == "lights";
    int count[rows][cols]{};
    float depth[rows][cols]{};
    const auto& assets = engine_.GetAssetMgr();
    const auto& vertices = assets.VertexArena();
    const auto& indices = assets.IndexArena();
    int peak = 0;
    std::string peakId;
    const auto project = [&](EntityId id)
    {
        if (id >= scene.alive.size() || !scene.alive[id]) return 0;
        const auto& renderer = scene.meshRenderers[id];
        if (!renderer || renderer->state != MeshRendererState::Ready) return 0;
        const auto& mesh = assets.GetMesh(renderer->mesh);
        const auto mvp = vp * ComposeModelMatrix(scene.transforms[id]);
        const int size = mesh.indexCount ? mesh.indexCount : mesh.vertexCount;
        const auto clip = [&](int k)
        {
            const auto i = mesh.indexCount ? indices[mesh.firstIndex + k] : k;
            return mvp * glm::vec4(vertices[mesh.firstVertex + i].position, 1);
        };
        int centres = 0;
        for (int k = 0; k + 2 < size; k += 3)
        {
            const glm::vec4 a = clip(k), b = clip(k+1), c = clip(k+2);
            if (!lights)
            {
                const auto p = (a + b + c) / 3.f;
                if (p.w < camera.nearPlane || p.w > camera.farPlane || std::abs(p.x) >= p.w || std::abs(p.y) >= p.w) continue;
                ++count[std::min(rows-1, int((1+p.y/p.w)*.5f*rows))][std::min(cols-1, int((1+p.x/p.w)*.5f*cols))];
                ++centres;
                continue;
            }
            // Clip the triangle at the near plane before the perspective divide.
            glm::vec3 polygon[4];
            int n = 0;
            const auto emit = [&](const glm::vec4& v)
            {
                polygon[n++] = {(1 + v.x/v.w)*.5f*cols, (1 + v.y/v.w)*.5f*rows, 1/v.w};
            };
            glm::vec4 prev = c;
            for (const auto& v : {a,b,c})
            {
                if ((prev.w < camera.nearPlane) != (v.w < camera.nearPlane))
                    emit(glm::mix(prev, v, (camera.nearPlane - prev.w) / (v.w - prev.w)));
                if (v.w >= camera.nearPlane) emit(v);
                prev = v;
            }
            for (int i = 2; i < n; ++i)
            {
                const auto& p = polygon[0];
                const auto& q = polygon[i-1];
                const auto& r = polygon[i];
                const auto lo = glm::max(glm::min(p, glm::min(q, r)), glm::vec3(0));
                const auto hi = glm::min(glm::max(p, glm::max(q, r)), glm::vec3(cols-1, rows-1, 1));
                if (lo.x >= cols || lo.y >= rows || hi.x < 0 || hi.y < 0) continue;
                const auto u = q-p, v = r-p;
                const float area = u.x*v.y - u.y*v.x;
                if (std::abs(area) < 1e-6f) continue;
                for (int y = int(lo.y); y <= int(hi.y); ++y)
                    for (int x = int(lo.x); x <= int(hi.x); ++x)
                    {
                        const float dx = x+.5f-p.x, dy = y+.5f-p.y;
                        const float s = (dx*v.y - dy*v.x)/area, t = (dy*u.x - dx*u.y)/area;
                        if (s >= 0 && t >= 0 && s+t <= 1)
                            depth[y][x] = std::max(depth[y][x], p.z + s*u.z + t*v.z);
                    }
            }
        }
        return centres;
    };
    for (const auto& [id, name] : previewIds_)
    {
        int centres = project(id);
        if (const auto it = characters_.find(name); it != characters_.end())
            for (const auto& joint : it->second.joints) centres += project(joint.first);
        if (centres > peak) { peak = centres; peakId = name; }
    }
    if (lights)
    {
        std::vector<glm::vec4> lamps;
        for (const auto& row : document_.at("entities"))
            if (row.at("kind") == "light" && row.at("intensity") > 0)
                lamps.emplace_back(Vector(row.at("transform").at("position")), row.at("radius").get<float>());
        struct Pane { glm::vec3 target, rise; glm::vec2 along; float width, height; };
        std::vector<Pane> panes;
        if (document_.contains("projectors"))
            for (const auto& row : document_.at("projectors"))
            {
                const auto light = Projector(row.at("id"));
                if (light.at("intensity") <= 0) continue;
                const auto target = Vector(light.at("target")), rise = Vector(light.at("position")) - target;
                const glm::vec2 dir(-rise.x, -rise.z);
                if (rise.y > 0) panes.push_back({target, rise, glm::length(dir) < 1e-5f ? glm::vec2(0,1) : glm::normalize(dir),
                                              light.at("width").get<float>(), light.at("height").get<float>()});
            }
        const auto eye = scene.transforms[*selected].position;
        const auto inverse = glm::inverse(vp);
        for (int y = 0; y < rows; ++y)
            for (int x = 0; x < cols; ++x)
            {
                if (depth[y][x] < 1/camera.farPlane) continue;
                const auto ray = inverse * glm::vec4((2*x+1.f)/cols-1, (2*y+1.f)/rows-1, 0, 1);
                const auto point = eye + (glm::vec3(ray) - eye*ray.w) / depth[y][x];
                for (const auto& lamp : lamps)
                    if (glm::distance(point, glm::vec3(lamp)) <= lamp.w) ++count[y][x];
                // Same parallel rectangular volume as render_projector.h, before masking.
                for (const auto& pane : panes)
                {
                    const float t = (point.y-pane.target.y)/pane.rise.y;
                    if (t < -.01f || t > 1.01f) continue;
                    const auto d = point - pane.target - pane.rise*t;
                    if (std::abs(d.x*pane.along.x + d.z*pane.along.y) <= .5f*pane.height &&
                        std::abs(d.x*pane.along.y - d.z*pane.along.x) <= .5f*pane.width) ++count[y][x];
                }
                peak = std::max(peak, count[y][x]);
            }
    }
    const float colors[][4] = {{.12f,.73f,.91f,.25f}, {1,.72f,.11f,.42f}, {1,.27f,.10f,.56f}, {1,.06f,.38f,.7f}};
    const float w = float(rect[2])/cols, h = float(rect[3])/rows;
    for (int y = 0; y < rows; ++y)
        for (int x = 0; x < cols; ++x)
        {
            const int value = count[y][x];
            if (!value) continue;
            const int color = lights ? std::min(value-1, 3) : (value >= 32 ? 3 : value >= 12 ? 2 : value >= 4 ? 1 : 0);
            BUI_raster_fill_rect(raster, rect[0]+x*w, rect[1]+y*h, w-1, h-1, colors[color]);
        }
    std::string legend = lights ? "EST   Light volumes   1 / 2 / 3 / 4+    Peak " + std::to_string(peak)
        : "EST   Triangle centres   1 / 4 / 12 / 32+    " + peakId + "  " + std::to_string(peak);
    if (structureDirty_) legend = "STALE PREVIEW   " + legend;
    const float background[4] = {.04f,.05f,.08f,.92f}, text[4] = {.94f,.97f,1,1};
    BUI_raster_set_font(raster, nullptr, 0);
    float width = 0;
    BUI_text_measure(nullptr, 0, 13, legend.c_str(), int(legend.size()), &width);
    if (width > rect[2]-95) legend = lights ? "EST   Lights" : "EST   Tris";
    BUI_raster_fill_rect(raster, rect[0]+6, rect[1]+6, std::min(float(rect[2]-12), width+74), 23, background);
    for (int i = 0; i < 4; ++i)
        BUI_raster_fill_rect(raster, rect[0]+12+i*13, rect[1]+12, 11, 11, colors[i]);
    BUI_raster_text(raster, rect[0]+69, rect[1]+22, legend.c_str(), int(legend.size()), 13, text);
}
