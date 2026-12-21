#define NOMINMAX
#include <windows.h>
#include <commdlg.h>
#pragma comment(lib, "Comdlg32.lib")
#include <algorithm>
#include <chrono>
#include <cctype>
#include <cstdint>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <future>
#include <iostream>
#include <limits>
#include <map>
#include <functional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#include <unordered_map>
#include <lightengine.h>
#ifdef LE_BUI
#include <editor/NativeEditorExtension.h>
#include <editor/ViewportState.h>
#include <editor/native/AreaTree.h>
#include "native_panel_workspace.h"
#include "native_ui.h"
#include <stb_image.h>
#else
#include <imgui.h>
#include <imgui_internal.h>
#endif
#include <nlohmann/json.hpp>
#include <util/MatrixUtils.h>
#include "character_preview.h"
#include "character_preview_mesh.h"
#include "catalog_summary.h"
#include "play_session.h"
#include "region_authoring.h"
#include <core/FrameContext.h>
#include <util/DocumentHistory.h>
#include <util/TransformTools.h>
#include <GLFW/glfw3.h>

namespace fs = std::filesystem;
using Json = nlohmann::json;

namespace
{
struct ProjectPlaySystem : ISystem {
    std::function<void(Scene&)> enter,exit;
    std::function<void(Scene&,const FrameContext&)> update;
    std::function<void(bool)> pause;
    std::function<void(Scene&,DebugRenderer&)> debug;
    void OnEnterPlay(Scene& scene) override { if(enter)enter(scene); }
    void OnExitPlay(Scene& scene) override { if(exit)exit(scene); }
    void Update(Scene& scene,const FrameContext& frame) override { if(update)update(scene,frame); }
    void OnPause(bool value) override { if(pause)pause(value); }
    void DrawDebug(Scene& scene,DebugRenderer& renderer) override {if(debug)debug(scene,renderer);}
};
struct TextureMemory
{
    int pixels, palette, tile, tileLimit;
};

TextureMemory TextureFootprint(const Json& texture)
{
    const std::string format = texture.value("format", "");
    if (format != "RGBA16" && format != "CI4" && format != "CI8")
        throw std::runtime_error("Texture format must be RGBA16, CI4 or CI8");
    for (const char* axis : {"width", "height"})
        if (!texture.contains(axis) || !texture.at(axis).is_number_integer() ||
            texture.at(axis) < 1 || texture.at(axis) > 64 ||
            (texture.at(axis).get<int>() & (texture.at(axis).get<int>() - 1)))
            throw std::runtime_error("Texture dimensions must be powers of two from 1 to 64");
    if (texture.contains("palette"))
    {
        const auto& palette=texture.at("palette");
        const int limit=format=="CI4"?16:256;
        if (format=="RGBA16" || !palette.is_array() || palette.empty() || palette.size()>limit)
            throw std::runtime_error("An authored palette requires CI4 (up to 16 colors) or CI8 (up to 256 colors)");
        for (const auto& entry : palette)
        {
            if (!entry.is_string()) throw std::runtime_error("Palette colors must be #RRGGBB strings");
            const std::string color=entry.get<std::string>();
            if (color.size()!=7 || color[0]!='#' || !std::all_of(color.begin()+1,color.end(),[](char c) {
                    return (c>='0'&&c<='9') || (c>='a'&&c<='f') || (c>='A'&&c<='F'); }))
                throw std::runtime_error("Palette colors must be #RRGGBB strings");
        }
    }
    const int width = texture.at("width"), height = texture.at("height");
    const int bits = format == "CI4" ? 4 : format == "CI8" ? 8 : 16;
    const int palette = format == "CI4" ? 32 : format == "CI8" ? 512 : 0;
    const int row = (width * bits + 7) / 8;
    const TextureMemory memory{row * height, palette, ((row + 7) & ~7) * height, palette ? 2048 : 4096};
    if (memory.tile > memory.tileLimit)
        throw std::runtime_error(palette ? "Indexed texture exceeds the 2 KiB pixel area; palettes use upper TMEM" :
                                          "RGBA16 texture exceeds the 4 KiB texture memory budget");
    return memory;
}

Json ReadJson(const fs::path& path)
{
    std::ifstream input(path);
    if (!input) throw std::runtime_error("Cannot read " + path.string());
    Json result;
    input >> result;
    return result;
}

std::string ReadText(const fs::path& path)
{
    std::ifstream input(path, std::ios::binary);
    if (!input) throw std::runtime_error("Cannot read " + path.string());
    return {std::istreambuf_iterator<char>(input), std::istreambuf_iterator<char>()};
}

struct SessionLock
{
    HANDLE handle = nullptr;
    ~SessionLock() { if (handle) CloseHandle(handle); }
    void Acquire(const fs::path& queue)
    {
        const auto name = L"Local\\DarkLantern64Editor-" + std::to_wstring(std::hash<std::wstring>{}(queue.wstring()));
        handle = CreateMutexW(nullptr, FALSE, name.c_str());
        if (!handle) throw std::runtime_error("Cannot acquire editor session lock");
        if (GetLastError() == ERROR_ALREADY_EXISTS) throw std::runtime_error("This project editor is already open. Return to its window.");
    }
};

void AtomicWrite(const fs::path& path, const std::string& text)
{
    fs::create_directories(path.parent_path());
    fs::path temporary = path;
    temporary += ".tmp";
    {
        std::ofstream output(temporary, std::ios::binary | std::ios::trunc);
        if (!output || !(output << text) || !output.flush())
            throw std::runtime_error("Cannot write " + temporary.string());
    }
    if (!MoveFileExW(temporary.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH))
        throw std::runtime_error("Cannot replace " + path.string());
}

std::wstring Quote(const std::wstring& value)
{
    // Windows argv quoting. No shell expansion and no executable user commands.
    std::wstring out = L"\"";
    size_t slashes = 0;
    for (wchar_t c : value)
    {
        if (c == L'\\') { ++slashes; continue; }
        if (c == L'\"') { out.append(slashes * 2 + 1, L'\\'); out += c; }
        else { out.append(slashes, L'\\'); out += c; }
        slashes = 0;
    }
    out.append(slashes * 2, L'\\');
    return out + L"\"";
}

int Run(const fs::path& cwd, const std::vector<std::wstring>& arguments, const fs::path& log, DWORD timeout = INFINITE)
{
    fs::create_directories(log.parent_path());
    std::wstring command;
    for (const auto& arg : arguments) { if (!command.empty()) command += L' '; command += Quote(arg); }
    SECURITY_ATTRIBUTES security{sizeof(SECURITY_ATTRIBUTES), nullptr, TRUE};
    HANDLE output = CreateFileW(log.c_str(), GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
                                &security, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (output == INVALID_HANDLE_VALUE) throw std::runtime_error("Cannot open process log");
    HANDLE input = CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE,
                               &security, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    startup.dwFlags = STARTF_USESTDHANDLES | STARTF_USESHOWWINDOW;
    startup.wShowWindow = SW_HIDE;
    startup.hStdOutput = output;
    startup.hStdError = output;
    startup.hStdInput = input;
    PROCESS_INFORMATION process{};
    BOOL started = CreateProcessW(nullptr, command.data(), nullptr, nullptr, TRUE, CREATE_NO_WINDOW,
                                  nullptr, cwd.c_str(), &startup, &process);
    CloseHandle(output);
    if (input != INVALID_HANDLE_VALUE) CloseHandle(input);
    if (!started) throw std::runtime_error("Cannot launch build tool (Windows error " + std::to_string(GetLastError()) + ")");
    const DWORD waited = WaitForSingleObject(process.hProcess, timeout);
    if (waited != WAIT_OBJECT_0)
    {
        TerminateProcess(process.hProcess, 1);
        CloseHandle(process.hThread);
        CloseHandle(process.hProcess);
        throw std::runtime_error("Tool exceeded its execution deadline");
    }
    DWORD code = 1;
    GetExitCodeProcess(process.hProcess, &code);
    CloseHandle(process.hThread);
    CloseHandle(process.hProcess);
    return static_cast<int>(code);
}

std::string Tail(const fs::path& path)
{
    std::ifstream input(path, std::ios::binary);
    if (!input) return {};
    input.seekg(0, std::ios::end);
    const auto length = input.tellg();
    input.seekg(std::max<std::streamoff>(0, static_cast<std::streamoff>(length) - 14000));
    return {std::istreambuf_iterator<char>(input), std::istreambuf_iterator<char>()};
}

Json ProjectTool(const fs::path& root, const fs::path& queue, const std::vector<std::wstring>& arguments)
{
    std::vector<std::wstring> command{L"python",(root/"tools/project_levels.py").wstring(),L"--root",root.wstring()};
    command.insert(command.end(),arguments.begin(),arguments.end());
    const auto log=queue/"project-tool.json";
    if (Run(root,command,log,120000)) throw std::runtime_error(Tail(log));
    return ReadJson(log);
}

bool focusProjectTabs = false;

#ifndef LE_BUI
void ProjectLayout(ImGuiID root)
{
    focusProjectTabs = true;
    ImGuiID main=root,objects,inspector;
    ImGui::DockBuilderSplitNode(main,ImGuiDir_Left,.18f,&objects,&main);
    ImGui::DockBuilderSplitNode(main,ImGuiDir_Right,.28f,&inspector,&main);
    ImGui::DockBuilderDockWindow("Viewport",main);
    ImGui::DockBuilderDockWindow("Objects",objects);
    for(const char* name:{"Inspector","Levels","Blockout & Groups","Assets","Environment","Animation",
        "Play Inspector","Build & Diagnostics","Project Status","Audio Memory","Controls","Image Viewer","Texture Browser"})
        ImGui::DockBuilderDockWindow(name,inspector);
}
#endif


struct JobResult { bool ok = false; std::string message; Json report; Json project; };

class DemoEditor
{
  public:
    explicit DemoEditor(fs::path root, fs::path source, bool isolated = false) : root_(fs::weakly_canonical(root)), queue_(root_ / ".dev/editor/project")
    {
        if (isolated)
        {
            source = fs::weakly_canonical(source);
            const auto stem=source.stem().string();
            if (source.parent_path() != root_/"content" || source.extension() != ".json" || stem.empty() ||
                stem.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")!=std::string::npos)
                throw std::runtime_error("Choose a JSON level directly inside this project's content directory");
            queue_ = source.filename() == "first_room.json" ? root_/".dev/editor" : root_/".dev/editor/scenes"/source.stem();
        }
        sessionLock_.Acquire(queue_);
        fs::create_directories(queue_ / "requests");
        fs::create_directories(queue_ / "responses");
        catalog_ = ProjectCommand({L"list"});
        if (catalog_.at("levels").empty()) throw std::runtime_error("The project needs at least one valid level in content/");
        std::string filename = source.filename().string();
        if (!isolated && fs::exists(queue_/"project-state.json"))
            try { filename = ReadJson(queue_/"project-state.json").value("last_level",filename); } catch (...) {}
        if (!LevelEntry(filename)) filename = catalog_.at("levels")[0].at("file");
        source_ = root_/"content"/filename;
        LoadAudio();
    }

    ~DemoEditor()
    {
#ifdef LE_BUI
        engine_.SetNativeEditorExtension(nullptr);
#endif
    }

    void Initialize()
    {
        const Json cooked = ProjectCommand({L"cook",L"--level",source_.wstring()});
        AdoptLevel(cooked);
#ifdef LE_BUI
        engine_.SetEditorLayout(queue_ / "layout-project-v3.ini");
        ConfigureNativeWorkspace();
#else
        engine_.SetEditorLayout(queue_ / "layout-project-v2.ini", ProjectLayout);
#endif
        engine_.SetSceneOpenHandler([this](const std::string& path) {
            try
            {
                for (const auto& level : catalog_.at("levels"))
                    if (path == "levels/" + level.at("stem").get<std::string>() + ".json")
                    { QueueAction({{"op","open"},{"file",level.at("file")}}); return; }
                throw std::runtime_error("Refresh the Levels list; that level is no longer registered");
            }
            catch (const std::exception& error) { status_=error.what(); }
        });
        auto playSystem=std::make_unique<ProjectPlaySystem>();
        playSystem->enter=[this](Scene& s){EnterNative(s);};
        playSystem->exit=[this](Scene& s){ExitNative(s);};
        playSystem->update=[this](Scene& s,const FrameContext& c){UpdateNative(s,c);};
        playSystem->pause=[this](bool){if(native_){dl_tick_clear_pending(&native_->clock);native_->injected={};}};
        playSystem->debug=[this](Scene& s,DebugRenderer& r){DrawSimulationDebug(s,r);};
        engine_.RegisterPlaySystem("DarkLantern shared simulation",std::move(playSystem));
        engine_.SetSimulationDebug(true);
        engine_.SetPlayRequestHandler([this]{nativeStart_=testStart_;nativeRequested_=true;});
        engine_.SetSceneSaveHandler([this] { if(!engine_.IsPlaying())saveRequested_=true; });
        engine_.SetCloseRequestHandler([this] {
            try
            {
                SyncPreviewTransforms();
                if (Busy() || !captureId_.empty()) { status_="Wait for the current operation before closing."; return false; }
                if (!pendingAction_.empty()) return false;
                if (HasUnsaved()) { QueueAction({{"op","close"}}); return false; }
                return true;
            }
            catch (const std::exception& error) { status_=error.what(); return false; }
        });
        engine_.Init(root_/"build/project/editor-assets", "DarkLantern64 | Project Editor");
        engine_.SetWindowSize(1440, 960);
        engine_.SetAuthoringCommandHandler([this](const std::string& op,std::optional<EntityId> id){editorCommands_.emplace_back(op,id);});
        LoadWorkspace();
#ifndef LE_BUI
        engine_.SetEditorMenuHandler([this]{DrawWorkspaceMenu();});
#endif
        engine_.SetEditorResourcePanelsVisible(panels_.at("Renderer resources"));
        initialized_=true;
        RegisterLevels();
        engine_.LoadScene(scenePath_);
        WriteSession();
    }

    void Loop()
    {
        while (engine_.IsRunning())
        {
            SyncStreamBoundsHandle();
            SyncPreviewTransforms();
            PollPreparation();
            PollJob();
            PollProjectStatus();
            PollCommands();
            auto actions=std::move(uiActions_);uiActions_.clear();
            for(auto& action:actions)try{action();}catch(const std::exception& e){status_=e.what();ShowPanel("Build & Diagnostics");}
            if(!engine_.IsEditorInteractionActive())ObserveDocument();
            auto commands=std::move(editorCommands_);editorCommands_.clear();
            for(const auto& [op,id]:commands)try {
                if(engine_.IsPlaying()||Busy())continue;
                Json args=Json::object();
                if(id&&previewIds_.contains(*id)){selected_=previewIds_.at(*id);args["ids"]=Json::array({selected_});}
                if(op=="select"){if(!id||!streamBoundsHandle_||*id!=*streamBoundsHandle_)ClearStreamBoundsHandle();selection_.clear();if(id&&previewIds_.contains(*id))selection_.insert(selected_);else if(!streamBoundsHandle_)selected_.clear();continue;}
                if(id && (id==streamBoundsHandle_ || id==projectorHandle_))continue;
                if(op=="add_box")AuthorCommand("add_blockout",args);
                else if(op=="add_light")AuthorCommand("add_game_object",{{"kind","light"}});
                else AuthorCommand(op=="duplicate"?"duplicate_entities":op=="delete"?"delete_entities":op,args);
            }catch(const std::exception& e){status_=e.what();}
            if (saveRequested_)
            {
                saveRequested_=false;
                if (!Busy() && pendingAction_.empty()) Save(false);
            }
            ProcessAction();
            if(nativeRequested_) {
                nativeRequested_=false;
                try{StartNative(nativeStart_);}catch(const std::exception& e){nativeError_=e.what();status_=e.what();ShowPanel("Play Inspector");}
            }
            if (reloadPreview_) { reloadPreview_ = false; ReloadPreviewKeepingCamera(); }
            if(structureDirty_&&!Busy()&&!engine_.IsPlaying()&&!engine_.IsEditorInteractionActive()&&pendingAction_.empty()&&lastPreviewDraft_!=AuthorSnapshot().dump()) {
                lastPreviewDraft_=AuthorSnapshot().dump();
                try{BeginPreparation("preview");}catch(const std::exception& e){status_=e.what();ShowPanel("Build & Diagnostics");}
            }
#ifdef LE_BUI
            RefreshNativeWorkspace();
#endif
            engine_.Update();
            engine_.Render();
            ++frame_;
            if (frame_ % 120 == 0)
                WriteEditorStatusState();
            if (!captureId_.empty() && frame_ >= captureFrame_)
            {
                const auto id = captureId_;
                captureId_.clear();
                const fs::path output = queue_ / "captures" / (id + ".png");
                fs::create_directories(output.parent_path());
                const bool ok = captureEditor_ ? engine_.CaptureEditorFramePng(output) : engine_.CaptureFramePng(output);
                Respond(id, ok, ok ? Json{{"path",output.string()},{"type",captureEditor_?"Project editor":"LightEngine viewport"}} : Json{{"error","Frame capture failed"}});
            }
        }
        engine_.ExitPlayMode();
        if (job_.valid()) { job_.wait(); PollJob(); }
        if(projectStatusJob_.valid()){projectStatusJob_.wait();PollProjectStatus();}
    }

  private:
    fs::path root_, queue_, source_, output_;
    SessionLock sessionLock_;
    LightEngine engine_;
    Json document_, report_, audioConfig_, audioDraft_, audioReport_;
    Json streamCookReport_=Json::object();
    fs::path streamCookReportPath_;
    Json prefabs_ = Json::array();
    char assetPackUri_[256] = "assets/loot/pack.json";
    char blenderScenePath_[512] = "";
    Json blenderImportReport_ = Json::object();
    std::string selectedPrefab_;
    std::string newEnemyType_ = "watchman";
    bool highlightNewProp_ = false;
    Scene* scene_ = nullptr;
    std::unordered_map<EntityId, std::string> previewIds_;
    std::unordered_map<EntityId, Transform> previewTransforms_;
    struct CharacterInstance
    {
        EntityId parent;
        CharacterPreviewAsset* data;
        std::optional<MeshRenderer> originalRenderer;
        std::vector<std::pair<EntityId,int>> joints;
        std::optional<MeshHandle> dynamicMesh;
        std::vector<Vertex> bindVertices, posedVertices;
        size_t tangentFallbackVertices = 0;
        int clip=0, blendClip=-1;
        float time=0, blend=0, headYaw=0, headPitch=0;
        bool playing=false;
        std::string diagnostic;
        DlAnimMatrix skin[DL_ANIMATION_MAX_BONES]{};
    };
    std::unordered_map<std::string,std::unique_ptr<CharacterPreviewAsset>> characterAssets_;
    std::unordered_map<std::string,CharacterInstance> characters_;
    Json characterDiagnostics_=Json::object();
    std::string scenePath_;
    Json catalog_, pendingAction_ = Json::object();
    std::string browserLevel_, sourceSnapshot_, testStart_ = "default", actionRequestId_;
    bool initialized_=false, saveRequested_=false, actionReady_=false, continueAfterSave_=false;
    bool showUnsaved_=false, showNew_=false, newDuplicate_=false, showDelete_=false;
    char newName_[65]="new_room", newTitle_[81]="New room";
    bool newInBundle_=true;
    std::string selected_, status_ = "Edit XYZ transforms or gameplay properties, then Save + Cook.";
    std::string audioStatus_, audioScenario_;
    std::string jobId_, jobSnapshot_, captureId_;
    std::future<JobResult> job_;
    bool dirty_ = false, reloadPreview_ = false, structureDirty_ = false, captureEditor_ = false;
    int frame_ = 0, captureFrame_ = 0;

#include "projectors.inc"
#include "native_play.inc"
#include "authoring.inc"
#include "workspace.inc"
#include "preparation.inc"
#include "stream_preview.inc"
#include "stream_workspace.inc"
#include "render_diagnostics.inc"
#include "project_status.inc"
#ifdef LE_BUI
#include "native_workspace.inc"
#include "native_authoring.inc"
#include "native_streaming.inc"
#include "native_diagnostics.inc"
#include "native_resources.inc"
#include "native_performance.inc"
#endif

    bool Busy() const { return job_.valid()||preparation_.valid(); }
    static std::string LevelLabel(std::string title)
    {
        const std::string prefix="DarkLantern64 - ";
        if (title.starts_with(prefix)) title.erase(0,prefix.size());
        return title;
    }
    bool HasUnsaved() const { return dirty_ || audioDraft_ != audioConfig_; }
    Json ProjectCommand(const std::vector<std::wstring>& arguments) { return ProjectTool(root_,queue_,arguments); }
    const Json* LevelEntry(const std::string& file) const
    {
        if (!catalog_.is_object() || !catalog_.contains("levels")) return nullptr;
        for (const auto& level : catalog_.at("levels")) if (level.at("file")==file) return &level;
        return nullptr;
    }
    void RegisterLevels()
    {
        if (!initialized_) return;
        std::vector<std::pair<std::string,std::string>> levels;
        for (const auto& level : catalog_.at("levels"))
        {
            const auto path="levels/"+level.at("stem").get<std::string>()+".json";
            levels.emplace_back(path,LevelLabel(level.at("title"))+" ("+level.at("file").get<std::string>()+")");
            engine_.OnLevelLoaded(path,[this](Scene& scene) { BindScene(scene); });
            engine_.OnUpdate(path,[this](Scene& scene,bool playing,FrameContext& frame) { if(!playing){UpdateCharacters(scene,frame.dt);UpdateStreamPreview(scene,frame);} });
#ifndef LE_BUI
            engine_.OnImGui(path,[this] { Draw(); });
#endif
        }
        engine_.SetRegisteredLevels(std::move(levels));
    }
    void RefreshLevels()
    {
        catalog_=ProjectCommand({L"list"});
        if (!LevelEntry(browserLevel_)) browserLevel_=source_.filename().string();
        RegisterLevels();
    }
    void WriteSession()
    {
        AtomicWrite(queue_/"project-state.json",Json{{"last_level",source_.filename().string()}}.dump(2));
        Json session={{"pid",GetCurrentProcessId()},{"root",root_.string()},
            {"source",source_.string()},{"output",output_.string()},{"scene_path",scenePath_},{"project_editor",true},
            {"operations",{"pick_editor","inspect","list_levels","open_level","create_level","duplicate_level","delete_level","update_level","play_level","play_menu",
                "drop_selection","save_prefab","place_prefab","add_game_object","set_game_object","undo","redo","add_blockout","select_entities","transform_selection","group_entities","duplicate_entities","delete_entities","refresh_preview","add_floor","add_transition","set_transition","delete_transition","import_blender_scene","import_asset_pack","add_prop","set_entity","add_enemy","duplicate_enemy","add_waypoint","delete_entity","set_environment","set_material",
                "set_preview_transform","get_animation","set_animation","focus_character","save","build","capture","get_layout","set_panel","reset_layout","get_project_status","get_streaming","get_render_diagnostics","refresh_render_diagnostics","select_resource_witness","assign_region","set_region","set_streaming","fit_region_bounds","create_region","rename_region","duplicate_region","delete_region","add_transition_pair","select_stream_bounds","move_stream_bounds","clear_stream_bounds","start_stream_preview","stop_stream_preview","inspect_stream_preview","step_stream_preview","set_stream_preview_camera","set_stream_preview_transport","select_stream_preview","start_play","stop_stream_preview","inspect_scene","query_play","set_play_debug","inspect_play","pause_play","step_play","restart_play","set_play_input","get_play_trace","export_replay","replay_play","reload","get_audio_memory","set_audio_config","recalculate_audio","quit"}}};
#ifdef LE_BUI
        for (const char* operation : {"set_area_editor", "split_area", "join_areas",
                                      "get_level_performance", "benchmark_level", "set_performance_overlay"})
            session["operations"].push_back(operation);
#endif
        session["operations"].push_back("keep_test_start");
        session["operations"].push_back("delete_test_start");
        session["operations"].push_back("set_render_settings");
        session["operations"].push_back("make_material_unique");
        for (const char* operation : {"add_projector","set_projector","select_projector","delete_projector"})
            session["operations"].push_back(operation);
        session.update(ProjectSessionIdentity());AtomicWrite(queue_/"session.json",session.dump(2));
    }
    void InvalidatePreviewAssets(const Json& cooked)
    {
        for (const auto& item : cooked.value("changed_preview_assets",Json::array()))
        {
            const fs::path path=item.get<std::string>();
            if (path.extension()==".gltf") engine_.GetAssetMgr().InvalidateMeshByPath(path);
            else engine_.GetAssetMgr().InvalidateTextureByPath(path);
        }
    }
    void AdoptLevel(const Json& cooked)
    {
        StopStreamPreview();ClearStreamBoundsHandle();streamSelectionId_.clear();streamSelectionKind_.clear();
        const fs::path source=cooked.at("source").get<std::string>();
        const auto snapshot=ReadText(source);
        if(cooked.contains("source_text")&&cooked.at("source_text")!=snapshot)
            throw std::runtime_error("Level changed while opening; retry to load the latest version");
        const Json document=Json::parse(snapshot);
        const std::string sourceSha=cooked.at("source_sha256");
        Json partition=nullptr;
        std::string partitionSnapshot,partitionSha;
        fs::path partitionPath;
        if(cooked.contains("streaming")&&cooked.at("streaming").is_object()){
            const auto& info=cooked.at("streaming");partitionPath=info.at("mission_manifest").get<std::string>();
            partitionSnapshot=ReadText(partitionPath);
            if(info.at("mission_text")!=partitionSnapshot)throw std::runtime_error("Partition changed while opening; retry to load both latest files");
            partition=Json::parse(partitionSnapshot);partitionSha=info.at("mission_manifest_sha256");
        }
        const fs::path output=cooked.at("output").get<std::string>();
        const std::string scenePath=cooked.at("scene_path");
        const Json report=cooked.at("report"),catalog=cooked.at("catalog");
        const std::string fingerprint=cooked.value("preview_fingerprint",std::string());
        const std::string selected=document.at("entities").empty()?"":document.at("entities")[0].at("id").get<std::string>();
        source_=source;sourceSnapshot_=snapshot;document_=document;sourceSavedSha_=sourceSha;
        streamDraft_=std::move(partition);streamSnapshot_=std::move(partitionSnapshot);
        streamSavedSha_=std::move(partitionSha);streamPath_=std::move(partitionPath);
        streamBoundsInputs_.clear();floorVertexInputs_.clear();
        activeProjector_.clear();projectorHandle_.reset();projectorOpen_=false;projectorProxies_.clear();
        history_.Reset(AuthorSnapshot());selection_.clear();lastPreviewDraft_.clear();
        output_=output;scenePath_=scenePath;report_=report;catalog_=catalog;
        AdoptDiagnostics(AuthorSnapshot());
        RefreshStreamCookReport();
        loadedPreviewFingerprint_=fingerprint;selected_=selected;
        browserLevel_=source_.filename().string(); testStart_="default";
        prefabs_=Json::array(); selectedPrefab_.clear();
        previewIds_.clear(); previewTransforms_.clear();
        dirty_=false; structureDirty_=false; reloadPreview_=false;
    }
    void OpenLevel(const std::string& file)
    {
        const Json cooked=ProjectCommand({L"cook",L"--level",fs::path(file).wstring()});
        InvalidatePreviewAssets(cooked);
        AdoptLevel(cooked);
        RegisterLevels();
        engine_.LoadScene(scenePath_);
        WriteSession();
        status_="Opened "+document_.at("title").get<std::string>()+".";
    }
    void QueueAction(Json action, const std::string& requestId={})
    {
        if (Busy() || !pendingAction_.empty() || !captureId_.empty()) throw std::runtime_error("Finish the current editor operation first");
        SyncPreviewTransforms();
        const auto op=action.at("op").get<std::string>();
        const bool leaving=op!="update" && (op!="delete" || action.at("file")==source_.filename().string());
        if (leaving && HasUnsaved() && !requestId.empty()) throw std::runtime_error("Unsaved changes; save/apply or discard before changing levels");
        if ((op=="delete" || op=="update" || op=="duplicate") && action.contains("file"))
        {
            const auto* level=LevelEntry(action.at("file"));
            if (!level) throw std::runtime_error("Level is no longer available");
            action["expected_sha256"]=level->at("source_sha256");
        }
        pendingAction_=std::move(action); actionRequestId_=requestId;
        actionReady_=!leaving || !HasUnsaved(); showUnsaved_=!actionReady_;
    }
    void ProcessAction()
    {
        if (!actionReady_ || pendingAction_.empty() || Busy()) return;
        const std::string pendingOp=pendingAction_.at("op");
        const bool leaving=pendingOp!="update" && (pendingOp!="delete" || pendingAction_.at("file")==source_.filename().string());
        if (leaving && HasUnsaved() && !pendingAction_.value("discard",false))
        {
            actionReady_=false;
            if (actionRequestId_.empty()) showUnsaved_=true;
            else
            {
                Respond(actionRequestId_,false,{{"error","New unsaved edits detected; save before changing levels"}});
                actionRequestId_.clear(); pendingAction_=Json::object();
            }
            return;
        }
        const Json action=pendingAction_;
        const auto request=actionRequestId_;
        pendingAction_=Json::object(); actionRequestId_.clear(); actionReady_=false;
        try
        {
            const std::string op=action.at("op");
            Json result;
            if(op=="open") {
                if(action.value("discard",false))audioDraft_=audioConfig_;
                BeginPreparation("open",action.at("file"),request);return;
            }
            if (action.value("discard",false)) { OpenLevel(source_.filename().string()); audioDraft_=audioConfig_; }
            if (op=="close") { engine_.RequestExit(); result={{"closing",true}}; }
            else if (op=="open") { OpenLevel(action.at("file")); result={{"source",source_.string()},{"scene_path",scenePath_}}; }
            else
            {
                RefreshLevels();
                std::vector<std::wstring> arguments{fs::path(op).wstring()};
                if (op!="create")
                {
                    if (action.at("file")==source_.filename().string() && ReadText(source_)!=sourceSnapshot_)
                        throw std::runtime_error("Active level changed on disk; reload or reconcile it before changing its project settings");
                    const auto* level=LevelEntry(action.at("file"));
                    if (!level) throw std::runtime_error("Level no longer exists");
                    arguments.insert(arguments.end(),{L"--level",fs::path(level->at("file").get<std::string>()).wstring(),
                        L"--expected-sha256",fs::path(action.at("expected_sha256").get<std::string>()).wstring()});
                }
                for (const char* key : {"name","title"}) if (action.contains(key))
                    arguments.insert(arguments.end(),{std::wstring(L"--")+fs::path(key).wstring(),fs::path(action.at(key).get<std::string>()).wstring()});
                if (action.contains("in_bundle")) arguments.insert(arguments.end(),{L"--in-bundle",action.at("in_bundle").get<bool>()?L"true":L"false"});
                if (op=="delete" && action.at("file")==source_.filename().string())
                {
                    const auto replacement=std::find_if(catalog_.at("levels").begin(),catalog_.at("levels").end(),[&](const Json& level) { return level.at("file")!=action.at("file"); });
                    if (replacement==catalog_.at("levels").end()) throw std::runtime_error("Keep at least one project level; create another before deleting this one");
                    OpenLevel(replacement->at("file"));
                }
                result=ProjectCommand(arguments);
                catalog_=result.at("catalog"); RegisterLevels();
                if (op=="create" || op=="duplicate") OpenLevel(result.at("level").at("file"));
                else if (op=="update")
                {
                    if (action.at("file")==source_.filename().string())
                    {
                        sourceSnapshot_=ReadText(source_);
                        if (action.contains("title")) document_["title"]=action.at("title");
                    }
                    status_="Updated level settings.";
                }
                else { browserLevel_=source_.filename().string(); status_="Level removed. Recoverable copy: "+result.value("backup",std::string(".dev/editor/deleted-levels")); }
                WriteSession();
            }
            Respond(request,true,result);
        }
        catch (const std::exception& error) { status_=error.what(); Respond(request,false,{{"error",error.what()}}); }
    }
    Json* Entity(const std::string& id)
    {
        for (auto& entity : document_["entities"]) if (entity["id"] == id) return &entity;
        return nullptr;
    }
    Json Layout() const
    {
#ifdef LE_BUI
        return NativeLayout();
#else
        Json windows = Json::array();
        for (const char* name : {"Objects","Inspector","Levels","Blockout & Groups","Assets","Environment","Animation",
                                "Play Inspector","Build & Diagnostics","Project Status","Audio Memory","Controls","Viewport","Entity List","Selected Entity","Image Viewer","Texture Browser"})
            if (auto* w = ImGui::FindWindowByName(name))
                windows.push_back({{"name",name},{"dock_id",w->DockId},{"position",{w->Pos.x,w->Pos.y}},
                                   {"size",{w->Size.x,w->Size.y}},{"active",bool(w->Active)},{"tab_id",w->TabId},{"tab_visible",bool(w->DockTabIsVisible)}});
        auto viewportSelection=engine_.GetEditorSelection();
        return {{"settings",(queue_/"layout-project-v2.ini").string()},{"windows",windows},{"panels",panels_},
            {"viewport_selection",viewportSelection?Json(*viewportSelection):Json(nullptr)},
            {"menus",{"File","Edit","Create","Window","View","Build","Help"}}};
#endif
    }
    void Respond(const std::string& id, bool ok, Json result)
    {
        if (id.empty()) return;
        AtomicWrite(queue_ / "responses" / (id + ".json"), Json{{"id",id},{"ok",ok},{"result",std::move(result)}}.dump(2));
    }
    void Save(bool build, const std::string& requestId = {}, const std::string& play = {})
    {
        if (Busy()) throw std::runtime_error("Build already running");
        jobId_ = requestId;
        jobSnapshot_ = document_.dump(2) + "\n";
        jobStreamSnapshot_=streamDraft_.is_null()?"":streamDraft_.dump(2)+"\n";
        status_ = build ? "Validating content, updating preview and building ROM..." : "Validating and cooking content...";
        const auto root = root_, queue = queue_, source = source_;
        const auto snapshot = jobSnapshot_;
        const auto savedSnapshot=sourceSnapshot_, preset=testStart_;
        const auto missionPath=streamPath_;
        const auto missionSnapshot=jobStreamSnapshot_,savedMissionSnapshot=streamSnapshot_;
        const auto sourceSha=sourceSavedSha_,missionSha=streamSavedSha_;
        job_ = std::async(std::launch::async, [root, queue, source, snapshot, savedSnapshot, preset, build, play,
            missionPath,missionSnapshot,savedMissionSnapshot,sourceSha,missionSha]() -> JobResult
        {
            Json cooked;bool committed=false;
            try
            {
                const auto stage = queue / "staging" / source.filename();
                if (ReadText(source)!=savedSnapshot) throw std::runtime_error("Level changed on disk. Your edits are retained; reload or reconcile the saved file before saving.");
                AtomicWrite(stage, snapshot);
                if(!missionSnapshot.empty()){
                    if(ReadText(missionPath)!=savedMissionSnapshot)throw std::runtime_error("Partition changed on disk. Both drafts are retained; reload or reconcile before saving.");
                    const auto missionStage=queue/"staging/partition.json";AtomicWrite(missionStage,missionSnapshot);
                    cooked=ProjectTool(root,queue,{L"save_pair",L"--level",source.wstring(),L"--staged",stage.wstring(),
                        L"--staged-mission",missionStage.wstring(),L"--expected-sha256",fs::path(sourceSha).wstring(),
                        L"--expected-mission-sha256",fs::path(missionSha).wstring()});
                }else{
                    cooked=ProjectTool(root,queue,{L"cook",L"--level",source.wstring(),L"--staged",stage.wstring()});
                    if (ReadText(source)!=savedSnapshot) throw std::runtime_error("Level changed during cooking; your edits are retained and the source was not overwritten.");
                    AtomicWrite(source,snapshot);
                }
                committed=true;
                Json report=cooked.at("report");
                if (build || !play.empty())
                {
                    std::vector<std::wstring> arguments{L"python",(root/"tools/build.py").wstring()};
                    if (play=="menu") arguments.insert(arguments.end(),{L"--bundle",(root/"content/level_bundle.json").wstring()});
                    else if(cooked.contains("streaming")&&cooked.at("streaming").is_object()) {
                        const auto& streaming=cooked.at("streaming");
                        if(!streaming.at("status").value("valid",false))
                            throw std::runtime_error("Authoring saved; stream ROM cook needs repair: "+streaming.at("status").value("error",std::string()));
                        if(!streaming.contains("bundle_id")||!streaming.at("bundle_id").is_string())
                            throw std::runtime_error("Authoring saved. Include this stream mission in the game menu before building or running its ROM.");
                        arguments.insert(arguments.end(),{L"--bundle",(root/"content/level_bundle.json").wstring(),
                            L"--start-level",fs::path(streaming.at("bundle_id").get<std::string>()).wstring()});
                    } else if (source == root/"content/meridian.json") {
                        // The chamber's lamps, page streaming and renderer are a dedicated ROM fixture.
                        arguments.push_back(L"--meridian");
                    } else arguments.insert(arguments.end(),{L"--level",source.wstring()});
                    if (play=="level" && preset!="default") arguments.insert(arguments.end(),{L"--start-preset",fs::path(preset).wstring()});
                    if (!play.empty()) arguments.push_back(L"--run");
                    const int code=Run(root,arguments,queue/"rom-build.log");
                    if (code) return {false,"Content saved and cooked; game build/launch failed.\n"+Tail(queue/"rom-build.log"),report,cooked};
                }
                return {true,!play.empty()?"Saved content and launched the game in Ares.":build?"Saved, cooked, and built ROM.":"Saved content and refreshed the preview.",report,cooked};
            }
            catch (const std::exception& error) {
                return committed?JobResult{false,error.what(),cooked.at("report"),cooked}:JobResult{false,error.what(),{}};
            }
        });
    }
    void PollJob()
    {
        if (!job_.valid() || job_.wait_for(std::chrono::seconds(0)) != std::future_status::ready) return;
        auto result = job_.get();
#ifdef LE_BUI
        if (benchmarkRunning_) { FinishLevelBenchmark(result); return; }
#endif
        if(result.project.is_object())for(const auto& warning:result.project.value("warnings",Json::array()))result.message+="\n"+warning.get<std::string>();
        status_ = result.message;
        if (!result.report.empty())
        {
            report_ = result.report;
            AdoptDiagnostics({{"scene",Json::parse(jobSnapshot_)},{"partition",jobStreamSnapshot_.empty()?Json(nullptr):Json::parse(jobStreamSnapshot_)}});
            dirty_ = document_.dump(2) + "\n" != jobSnapshot_;
            if (!dirty_) structureDirty_ = false;
            sourceSnapshot_=jobSnapshot_;
            if(result.project.contains("source_sha256"))sourceSavedSha_=result.project.at("source_sha256");
            if(!jobStreamSnapshot_.empty()){
                streamSnapshot_=jobStreamSnapshot_;
                streamSavedSha_=result.project.at("streaming").at("mission_manifest_sha256");
            }
            RefreshStreamCookReport();
            UpdateAuthorDirty();
            InvalidatePreviewAssets(result.project);
            try { RefreshLevels(); }
            catch (const std::exception& error)
            {
                result.ok=false; result.message+="\nSaved, but the project catalog could not refresh: "+std::string(error.what()); status_=result.message;
            }
            reloadPreview_ = true;
        }
        if (continueAfterSave_)
        {
            continueAfterSave_=false;
            if (result.ok && !HasUnsaved())
            {
                if (pendingAction_.value("file",std::string())==source_.filename().string())
                    if (const auto* level=LevelEntry(source_.filename().string())) pendingAction_["expected_sha256"]=level->at("source_sha256");
                actionReady_=true;
            }
            else { pendingAction_=Json::object(); actionRequestId_.clear(); }
        }
#ifdef LE_BUI
        if (benchmarkAfterSave_)
        {
            benchmarkAfterSave_ = false;
            if (result.ok && !dirty_) { StartLevelBenchmark(); return; }
            if (result.ok)
            {
                result.ok = false;
                result.message = status_ = "Edited during save. Benchmark again to include the latest changes.";
            }
        }
#endif
        if(!result.ok)ShowPanel("Build & Diagnostics");
        Respond(jobId_, result.ok, {{"message",result.message},{"report",result.report}});
        jobId_.clear();
    }
    static glm::vec3 Vector(const Json& value)
    {
        return {value[0].get<float>(), value[1].get<float>(), value[2].get<float>()};
    }
    static Transform PreviewTransform(const Json& value)
    {
        Transform result;
        result.position = Vector(value.at("position"));
        result.rotation = glm::quat(glm::radians(Vector(value.at("rotation"))));
        result.scale = Vector(value.at("scale"));
        return result;
    }
    static void CheckVector(const Json& value, const std::string& label, float minimum, float maximum)
    {
        if (!value.is_array() || value.size() != 3) throw std::runtime_error(label + " must contain XYZ");
        for (const auto& component : value)
            if (!component.is_number() || !std::isfinite(component.get<float>()) ||
                component.get<float>() < minimum || component.get<float>() > maximum)
                throw std::runtime_error(label + " contains an invalid or out-of-range value");
    }
    static void PatchTransform(Json& transform, const Json& patch)
    {
        if (!patch.is_object()) throw std::runtime_error("transform must be an object");
        for (const auto& [key, value] : patch.items())
        {
            if (key == "position") CheckVector(value, key, -1024, 1024);
            else if (key == "rotation") CheckVector(value, key, -3600, 3600);
            else if (key == "scale") CheckVector(value, key, .001f, 1024);
            else throw std::runtime_error("Unknown transform field: " + key);
            transform[key] = value;
        }
    }
    void BindScene(Scene& scene)
    {
        streamBoundsHandle_.reset();streamHandleBounds_=nullptr;
        scene_ = &scene;
        previewIds_.clear(); previewTransforms_.clear();
        for (EntityId id : scene.AliveEntities())
            if (auto* entity = Entity(scene.names[id]))
            {
                previewIds_[id] = scene.names[id];
                scene.transforms[id] = PreviewTransform(entity->at("transform"));
                previewTransforms_[id] = scene.transforms[id];
            }
        BindProjectors(scene);
        BindCharacters(scene);
        BindStreamPreview(scene);
        scene.renderablesDirty = true;
    }
    static bool UniformScale(const Transform& transform)
    {
        return transform.scale.x>0 && std::abs(transform.scale.x-transform.scale.y)<.00001f &&
               std::abs(transform.scale.x-transform.scale.z)<.00001f;
    }
    fs::path CharacterAssetPath(const std::string& uri) const
    {
        const fs::path base=fs::weakly_canonical(root_/"build/project/editor-assets");
        const fs::path relative=uri.starts_with("file://")?uri.substr(7):uri;
        if (relative.is_absolute() || relative.has_root_name() || relative.empty())
            throw std::runtime_error("Character preview mesh must use a project asset URI");
        for (const auto& part : relative) if (part=="..") throw std::runtime_error("Character preview mesh escapes project assets");
        const auto path=fs::weakly_canonical(base/relative);
        const auto child=path.lexically_relative(base);
        if (child.empty() || *child.begin()==".." || !fs::is_regular_file(path))
            throw std::runtime_error("Cooked character preview mesh is missing or outside project assets");
        return path;
    }
    void BindCharacters(Scene& scene)
    {
        characters_.clear(); characterAssets_.clear(); characterDiagnostics_=Json::object();
        const Json assets=ResolvedDefinitions("assets");
        for (const auto& [id,sourceId] : previewIds_)
        {
            const auto* entity=Entity(sourceId);
            if (!entity || !entity->contains("model")) continue;
            const auto model=entity->at("model").get<std::string>();
            const auto source=std::find_if(assets.begin(),assets.end(),[&](const Json& row) { return row.at("id")==model; });
            if (source==assets.end() || source->value("type",std::string())!="character") continue;
            try
            {
                if (!characterAssets_.contains(model))
                {
                    const auto path=root_/"build/project/editor-assets/characters"/source_.stem()/(model+".json");
                    if (!fs::exists(path)) throw std::runtime_error("Cooked character preview is pending. Save + Cook this level.");
                    auto data=std::make_unique<CharacterPreviewAsset>(ReadJson(path));
                    if (data->crossJointTriangles && data->bindPositions.empty())
                        throw std::runtime_error("Connected character preview is pending. Save + Cook to export its full bind mesh.");
                    if (!data->crossJointTriangles && data->meshes.empty())
                        throw std::runtime_error("Cooked character joint meshes are missing. Save + Cook this level.");
                    for (const auto& mesh : data->meshes) CharacterAssetPath(mesh.uri);
                    characterAssets_.emplace(model,std::move(data));
                }
                if (!scene.meshRenderers[id] || !scene.materialSrc[id]) throw std::runtime_error("Character bind-pose material is unavailable");
                CharacterInstance instance{};
                instance.parent=id; instance.data=characterAssets_.at(model).get();
                instance.originalRenderer=scene.meshRenderers[id];
                if (instance.data->crossJointTriangles)
                {
                    MeshData mesh;
                    const auto& data=*instance.data;
                    mesh.indices=data.indices;
                    for (size_t vertex=0;vertex<data.bindPositions.size();++vertex)
                    {
                        Vertex value;
                        const auto& p=data.bindPositions[vertex]; const auto& n=data.bindNormals[vertex];
                        value.position={p.x,p.y,p.z}; value.normal={n.x,n.y,n.z};
                        const auto uv=CharacterPreviewAsset::ToLightEngineUv(data.bindUvs[vertex]);
                        value.texcoord={uv.u,uv.v};
                        mesh.vertices.push_back(value);
                    }
                    instance.tangentFallbackVertices=PrepareCharacterPreviewTangents(mesh);
                    instance.bindVertices=mesh.vertices; instance.posedVertices=mesh.vertices;
                    const auto uri="gen://dl64-character/"+source_.stem().string()+"/"+sourceId+"/"+data.topologyHash;
                    instance.dynamicMesh=engine_.GetAssetMgr().RegisterImportedMesh(uri,std::move(mesh));
                    scene.meshSrc[id]=uri;
                    scene.meshRenderers[id]->mesh=*instance.dynamicMesh;
                    scene.meshRenderers[id]->state=MeshRendererState::Ready;
                }
                else for (const auto& mesh : instance.data->meshes)
                {
                    const auto part=scene.NewEntity(sourceId+" / "+instance.data->asset.bones[mesh.joint].name);
                    scene.isImported[part.id]=true;
                    scene.meshSrc[part.id]=mesh.uri.starts_with("file://")?mesh.uri:"file://"+mesh.uri;
                    scene.materialSrc[part.id]=scene.materialSrc[id];
                    scene.entityMaterialId[part.id]=scene.entityMaterialId[id];
                    scene.materialOverrides[part.id]=scene.materialOverrides[id];
                    scene.shadowsEnabled[part.id]=scene.shadowsEnabled[id];
                    scene.meshRenderers[part.id]=MeshRenderer{};
                    instance.joints.emplace_back(part.id,mesh.joint);
                }
                characters_.emplace(sourceId,std::move(instance));
            }
            catch (const std::exception& error) { characterDiagnostics_[sourceId]=error.what(); }
        }
        UpdateCharacters(scene,0);
    }
    void UpdateCharacters(Scene& scene,float dt)
    {
        for (auto& [name,instance] : characters_)
        {
            if (instance.parent>=scene.alive.size() || !scene.alive[instance.parent]) {
                // Joint pieces are independent scene entities. They must follow
                // the parent's published stream membership as one character.
                for(const auto& [id,bone]:instance.joints)if(id<scene.alive.size())scene.alive[id]=false;
                continue;
            }
            const auto& asset=instance.data->asset;
            if (instance.playing && instance.clip>=0)
            {
                const auto& clip=asset.clips[instance.clip];
                instance.time+=std::clamp(dt,0.f,.1f);
                if (clip.loop) instance.time=std::fmod(instance.time,clip.duration);
                else if (instance.time>=clip.duration) { instance.time=clip.duration; instance.playing=false; }
            }
            const bool uniform=instance.dynamicMesh.has_value() || UniformScale(scene.transforms[instance.parent]);
            instance.diagnostic=uniform?"":"Animation preview needs uniform XYZ scale. The bind pose remains visible.";
            bool sampled=false;
            if(nativePresentation_&&native_) {
                const DlEnemy* enemy=nullptr;
                for(int i=0;i<native_->game.enemy_count;++i)if(name==native_->level.enemies[i].id)enemy=&native_->game.enemies[i];
                const auto d=dl_animation_decide(&asset,enemy,dl_player_eye(&native_->game),native_->game.elapsed);
                sampled=dl_animation_pose(&asset,d.first,d.first_time,d.second,d.second_time,d.blend,d.head_yaw,d.head_pitch,instance.skin);
            } else sampled=dl_animation_pose(&asset,instance.clip,instance.time,instance.blendClip,instance.time,
                instance.blend,glm::radians(instance.headYaw),glm::radians(instance.headPitch),instance.skin);
            if (!sampled) instance.diagnostic="The N64 pose sampler rejected the preview state.";
            if (instance.dynamicMesh && sampled)
            {
                for (size_t vertex=0;vertex<instance.bindVertices.size();++vertex)
                {
                    const auto& source=instance.bindVertices[vertex];
                    auto& output=instance.posedVertices[vertex];
                    const auto& skin=instance.skin[asset.vertex_bones[vertex]];
                    const auto point=dl_animation_point(&skin,{source.position.x,source.position.y,source.position.z});
                    output.position={point.x,point.y,point.z};
                    const auto direction=[&](glm::vec3 input) {
                        const auto result=dl_animation_normal(&skin,{input.x,input.y,input.z});
                        return glm::vec3(result.x,result.y,result.z);
                    };
                    output.normal=direction(source.normal); output.tangent=direction(source.tangent);
                    output.bitangent=direction(source.bitangent);
                }
                if (!engine_.GetAssetMgr().UpdateMeshVertices(*instance.dynamicMesh,instance.posedVertices))
                    instance.diagnostic="LightEngine rejected the fixed-topology character deformation.";
            }
            else if (!uniform || !sampled) scene.meshRenderers[instance.parent]=instance.originalRenderer;
            else scene.meshRenderers[instance.parent].reset();
            const auto parent=ComposeModelMatrix(scene.transforms[instance.parent]);
            for (const auto& [id,bone] : instance.joints)
            {
                scene.alive[id]=uniform && sampled;
                if (!scene.alive[id]) continue;
                glm::mat4 skin(1.f);
                for (int row=0;row<3;++row) for (int column=0;column<4;++column) skin[column][row]=instance.skin[bone].m[row*4+column];
                DecomposeModelMatrix(parent*skin,scene.transforms[id]);
            }
            scene.renderablesDirty=true;
        }
    }
    Json AnimationState()
    {
        Json instances=Json::array();
        for (const auto& [id,instance] : characters_)
        {
            const auto& asset=instance.data->asset;
            Json clips=Json::array(),matrices=Json::array();
            for (int i=0;i<asset.clip_count;++i)
                clips.push_back({{"id",asset.clips[i].id},{"duration",asset.clips[i].duration},{"loop",asset.clips[i].loop},
                    {"samples",asset.clips[i].sample_count},{"events",asset.clips[i].event_count}});
            for (int i=0;i<asset.bone_count;++i) matrices.push_back(std::vector<float>(instance.skin[i].m,instance.skin[i].m+12));
            instances.push_back({{"id",id},{"asset",asset.id},{"status",instance.diagnostic.empty()?"ready":"unsupported"},
                {"diagnostic",instance.diagnostic},{"bones",asset.bone_count},{"encoded_bytes",asset.encoded_bytes},{"clips",clips},
                {"preview_geometry",instance.dynamicMesh?"connected one-weight mesh":"rigid joint parts"},
                {"cross_joint_triangles",instance.data->crossJointTriangles},
                {"source_sha256",instance.data->sourceHash},{"topology_sha256",instance.data->topologyHash},
                {"dynamic_mesh_handle",instance.dynamicMesh?Json(*instance.dynamicMesh):Json(nullptr)},
                {"tangent_fallback_vertices",instance.tangentFallbackVertices},
                {"clip",instance.clip<0?"rest":asset.clips[instance.clip].id},{"time",instance.time},{"playing",instance.playing},
                {"blend_clip",instance.blendClip<0?"rest":asset.clips[instance.blendClip].id},{"blend",instance.blend},
                {"head_yaw",instance.headYaw},{"head_pitch",instance.headPitch},{"head_supported",asset.head_bone>=0},{"head_bone",asset.head_bone},
                {"skin_matrices",matrices}});
        }
        return {{"implementation","shared N64 sampler / one-weight preview"},{"instances",instances},{"diagnostics",characterDiagnostics_},
            {"vertex_arena_count",initialized_?engine_.GetAssetMgr().VertexArena().size():0}};
    }
    void SetAnimation(const Json& args)
    {
        if (!args.is_object() || !args.contains("id")) throw std::runtime_error("set_animation requires a character entity id");
        const auto id=args.at("id").get<std::string>();
        if (!characters_.contains(id)) throw std::runtime_error("Character preview unavailable; inspect get_animation diagnostics");
        auto next=characters_.at(id);
        const auto& asset=next.data->asset;
        for (const auto& [key,value] : args.items())
        {
            if (key=="id") continue;
            if (key=="clip" || key=="blend_clip")
            {
                const auto clip=value.get<std::string>();
                const int index=clip=="rest"?-1:dl_animation_find_clip(&asset,clip.c_str());
                if (index<0 && clip!="rest") throw std::runtime_error("Unknown character animation clip");
                (key=="clip"?next.clip:next.blendClip)=index;
            }
            else if (key=="playing") next.playing=value.get<bool>();
            else
            {
                if (!value.is_number() || !std::isfinite(value.get<float>())) throw std::runtime_error("Animation settings need finite numbers");
                const float number=value.get<float>();
                if (key=="time" && number>=0 && number<=600) next.time=number;
                else if (key=="blend" && number>=0 && number<=1) next.blend=number;
                else if (key=="head_yaw" && number>=-45 && number<=45) next.headYaw=number;
                else if (key=="head_pitch" && number>=-25 && number<=25) next.headPitch=number;
                else throw std::runtime_error("Unknown or out-of-range animation setting: "+key);
            }
        }
        characters_.at(id)=std::move(next);
        if (scene_) UpdateCharacters(*scene_,0);
    }
    void FocusCharacter(const std::string& id)
    {
        if (!scene_ || !scene_->cameraId || !characters_.contains(id))
            throw std::runtime_error("Select a cooked character with an available editor camera");
        auto& instance=characters_.at(id);
        UpdateCharacters(*scene_,0);
        if (!instance.diagnostic.empty()) throw std::runtime_error(instance.diagnostic);
        glm::vec3 lower(std::numeric_limits<float>::max()),upper(-std::numeric_limits<float>::max());
        bool found=false;
        // Current sampled-part bounds frame the actual pose, avoiding the much
        // looser conservative all-animation sphere used by the runtime culler.
        auto parts=instance.joints;
        if (instance.dynamicMesh) parts.emplace_back(instance.parent,0);
        for (const auto& [part,bone] : parts)
        {
            const auto& renderer=scene_->meshRenderers[part];
            if (!renderer || renderer->state!=MeshRendererState::Ready) continue;
            const auto& mesh=engine_.GetAssetMgr().GetMesh(renderer->mesh);
            const auto transform=ComposeModelMatrix(scene_->transforms[part]);
            for (int corner=0;corner<8;++corner)
            {
                const glm::vec3 point=transform*glm::vec4(corner&1?mesh.localMax.x:mesh.localMin.x,
                    corner&2?mesh.localMax.y:mesh.localMin.y,corner&4?mesh.localMax.z:mesh.localMin.z,1);
                lower=glm::min(lower,point); upper=glm::max(upper,point); found=true;
            }
        }
        if (!found) throw std::runtime_error("Character preview is still loading; try Focus guard again");
        const auto cameraId=*scene_->cameraId;
        if (!scene_->cameras[cameraId]) throw std::runtime_error("Active editor camera is unavailable");
        auto& camera=*scene_->cameras[cameraId];
        auto& transform=scene_->transforms[cameraId];
        const glm::vec3 target=(lower+upper)*.5f;
        const float radius=std::max(.25f,glm::length(upper-lower)*.5f);
        const float distance=radius/std::sin(glm::radians(std::clamp(camera.fov,20.f,100.f))*.5f)*1.15f;
        const glm::vec3 direction=scene_->transforms[instance.parent].rotation*glm::normalize(glm::vec3(.38f,.14f,1.f));
        transform.position=target+direction*distance;
        transform.rotation=glm::quatLookAt(glm::normalize(target-transform.position),glm::vec3(0,1,0));
        camera.orbitDistance=distance;
        selected_=id;
    }
    void PushTransform(const std::string& id)
    {
        if (!scene_) return;
        for (const auto& [previewId, sourceId] : previewIds_)
            if (sourceId == id && scene_->alive[previewId])
            {
                scene_->transforms[previewId] = PreviewTransform(Entity(id)->at("transform"));
                previewTransforms_[previewId] = scene_->transforms[previewId];
                scene_->renderablesDirty = true;
            }
    }
    void SyncPreviewTransforms()
    {
        if(engine_.IsPlaying())return;
        if (!scene_) return;
        SyncProjectors(*scene_,true,projectorOpen_);
        for (const auto& [id, sourceId] : previewIds_)
        {
            if (id >= scene_->alive.size() || !scene_->alive[id]) continue;
            // Deleted canonical objects can remain in the old preview until the
            // next cook. Their stale gizmos must never recreate source content.
            if (!Entity(sourceId)) continue;
            const auto& current = scene_->transforms[id];
            const auto& old = previewTransforms_.at(id);
            const bool moved = glm::length(current.position-old.position) > .00001f;
            const bool scaled = glm::length(current.scale-old.scale) > .00001f;
            const bool rotated = std::abs(glm::dot(current.rotation,old.rotation)) < .9999999f;
            if (!moved && !scaled && !rotated) continue;
            Json patch = Json::object();
            if (moved) patch["position"] = {current.position.x,current.position.y,current.position.z};
            if (scaled) patch["scale"] = {current.scale.x,current.scale.y,current.scale.z};
            if (rotated)
            {
                auto degrees = glm::degrees(glm::eulerAngles(current.rotation));
                patch["rotation"] = {degrees.x,degrees.y,degrees.z};
            }
            try
            {
                auto* entity = Entity(sourceId);
                Json transform = entity->at("transform");
                PatchTransform(transform,patch);
                (*entity)["transform"] = transform;
                selected_ = sourceId;
                dirty_ = true;
                previewTransforms_[id] = current;
            }
            catch (const std::exception& error) { status_ = error.what(); }
        }
    }
    const Json& EnemyTypes() const
    {
        static const Json empty = Json::array();
        return report_.contains("enemy_types") ? report_.at("enemy_types") : empty;
    }
    const Json& EnemyType(const std::string& id) const
    {
        for (const auto& type : EnemyTypes()) if (type.at("id") == id) return type;
        throw std::runtime_error("Unknown enemy type: " + id + ". Rebuild the editor content catalog if code changed.");
    }
    std::string DefinitionOrigin(const std::string& id) const
    {
        if (!report_.contains("resolved_catalog")) return {};
        const auto& origins=report_.at("resolved_catalog").at("origins");
        return origins.value(id,std::string());
    }
    Json ResolvedDefinitions(const char* group) const
    {
        // Live local edits stay authoritative. Linked definitions are a cooked
        // read-only catalog and are never appended to the saved document.
        Json result=document_.at(group);
        if (report_.contains("resolved_catalog"))
            for (const auto& item : report_.at("resolved_catalog").at(group))
                if (!DefinitionOrigin(item.at("id").get<std::string>()).empty()) result.push_back(item);
        return result;
    }
    Json PrefabCatalog() const
    {
        Json result=prefabs_;
        if (report_.contains("resolved_catalog"))
            for (const auto& item : report_.at("resolved_catalog").at("prefabs")) result.push_back(item);
        return result;
    }
    Json EnemyPrefab(const std::string& typeId) const
    {
        const auto& type=EnemyType(typeId);
        const auto prefabId=type.value("visual_prefab",std::string());
        for (const auto& prefab : PrefabCatalog()) if (prefab.at("id")==prefabId) return prefab;
        throw std::runtime_error("No shared visual prefab for enemy type " + typeId + ". Link its asset pack and Save + Cook.");
    }
    bool UsesTypeVisual(const Json& entity) const
    {
        const auto& type=EnemyType(entity.value("enemy_type",std::string("watchman")));
        if (!type.contains("visual_prefab")) return false;
        const auto prefab=EnemyPrefab(type.at("id"));
        return entity.value("model",std::string())==prefab.at("model").get<std::string>() &&
               entity.value("material",std::string())==prefab.at("material").get<std::string>();
    }
    static bool ValidId(const std::string& id)
    {
        return !id.empty() && id.size() <= 64 &&
            ((id[0] >= 'A' && id[0] <= 'Z') || (id[0] >= 'a' && id[0] <= 'z')) &&
            id.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-") == std::string::npos;
    }
    std::set<std::string> UsedIds() const
    {
        std::set<std::string> used;
        for (const char* group : {"assets","materials","entities"})
            for (const auto& item : document_.at(group)) used.insert(item.at("id").get<std::string>());
        for (const char* group : {"assets","materials"})
            for (const auto& item : ResolvedDefinitions(group)) used.insert(item.at("id").get<std::string>());
        for (const auto& item : document_.value("projectors", Json::array())) used.insert(item.at("id").get<std::string>());
        return used;
    }
    static std::string NewId(const Json& args, const char* key, const std::string& prefix, std::set<std::string>& used)
    {
        std::string result;
        if (args.contains(key))
        {
            if (!args.at(key).is_string()) throw std::runtime_error(std::string(key) + " must be a stable ID string");
            result = args.at(key).get<std::string>();
            if (!ValidId(result) || used.contains(result)) throw std::runtime_error("Invalid or already used object ID: " + result);
        }
        else
        {
            for (int suffix = 1; ; ++suffix)
            {
                result = prefix.substr(0, 52) + "-" + std::to_string(suffix);
                if (!used.contains(result)) break;
            }
        }
        used.insert(result);
        return result;
    }
    size_t AuthorLimit(const char* key,size_t fallback) const {
        return report_.contains("limits")&&report_.at("limits").contains(key)?report_.at("limits").at(key).get<size_t>():fallback;
    }
    void CheckAuthorCapacity(const Json& document) const {
        size_t models=0,enemies=0,boxes=0,floors=0,lights=0,objects=0;
        for(const auto& row:document.at("entities")){const std::string kind=row.at("kind");
            models+=row.contains("model");enemies+=kind=="guard";boxes+=row.contains("collider");floors+=row.contains("floor");lights+=kind=="light";
            objects+=kind=="door"||kind=="control"||kind=="loot"||kind=="objective";}
        if(document.at("entities").size()>AuthorLimit("entities",256)||models>AuthorLimit("models",128)||
            enemies>AuthorLimit("enemies",16)||boxes>AuthorLimit("colliders",256)||floors>AuthorLimit("floors",64)||
            lights>AuthorLimit("lights",16)||objects>AuthorLimit("interactive_objects",64))
            throw std::runtime_error("Scene exceeds its prepared authoring profile object/model/collision limits");
    }
    void CheckCapacity(size_t extraEntities, int extraEnemies) const
    {
        if (document_.at("entities").size() + extraEntities > AuthorLimit("entities",256)) throw std::runtime_error("The source profile object limit is reached");
        int count = 0;
        size_t models=0;
        for (const auto& entity : document_.at("entities")){if (entity.at("kind") == "guard") ++count;models+=entity.contains("model");}
        if (count + extraEnemies > (int)AuthorLimit("enemies",16)) throw std::runtime_error("The source profile enemy limit is reached");
        if(models+(size_t)extraEnemies>AuthorLimit("models",128))throw std::runtime_error("The source profile model limit is reached");
    }
    Json PlacementPosition(const Json& args)
    {
        if (args.contains("position")) { CheckVector(args.at("position"),"position",-1024,1024); return args.at("position"); }
        if (const auto* selected = Entity(selected_); selected &&
            (selected->at("kind") == "guard" || selected->at("kind") == "waypoint" || selected->at("kind") == "spawn"))
            return selected->at("transform").at("position");
        for (const char* kind : {"guard","spawn"})
            for (const auto& entity : document_.at("entities"))
                if (entity.at("kind") == kind) return entity.at("transform").at("position");
        return Json::array({0,0,0});
    }
    void StructureChanged(const std::string& id)
    {
        selected_ = id;
        dirty_ = structureDirty_ = true;
        status_ = "Object list updated. Set XYZ placement, then Save + Cook to refresh viewport models and markers.";
    }
    Json ImportBlenderScene(const Json& args)
    {
        if(Busy() || engine_.IsPlaying())throw std::runtime_error("Finish Play/preparation before importing Blender changes");
        if(ReadText(source_)!=sourceSnapshot_)throw std::runtime_error("Level changed on disk; reload before importing Blender changes. Your draft is retained.");
        fs::path exchange=args.value("path",std::string(blenderScenePath_));
        if(exchange.empty()) {
            const auto folder=root_/"build/blender"/source_.stem();
            std::vector<fs::path> candidates;
            if(fs::exists(folder))for(const auto& entry:fs::directory_iterator(folder))
                if(entry.is_directory()&&fs::exists(entry.path()/"scene.json"))candidates.push_back(entry.path()/"scene.json");
            if(candidates.size()!=1)throw std::runtime_error("Export from Blender first. If several checkouts exist, enter the desired scene.json path in Blender export path.");
            exchange=candidates.front();
        }
        if(exchange.is_relative())exchange=root_/exchange;
        if(ReadJson(exchange).at("level")!=source_.filename().string())throw std::runtime_error("This Blender export belongs to a different level");
        const auto stage=queue_/"staging/blender-draft.json";
        const auto expected=queue_/"staging/blender-expected.json";
        const auto output=queue_/"staging/blender-result.json";
        AtomicWrite(stage,document_.dump(2)+"\n");AtomicWrite(expected,sourceSnapshot_);
        const int code=Run(root_,{L"python",(root_/"tools/blender_scene.py").wstring(),L"import",
            L"--exchange",exchange.wstring(),L"--staged",stage.wstring(),L"--expected-source",expected.wstring(),
            L"--report",output.wstring()},queue_/"blender-import.log",120000);
        if(code)throw std::runtime_error(Tail(queue_/"blender-import.log"));
        auto result=ReadJson(output);
        blenderImportReport_=result;blenderImportReport_.erase("document");
        sourceSnapshot_=ReadText(source_);document_=Json::parse(sourceSnapshot_);
        RefreshLevels();if(const auto* entry=LevelEntry(source_.filename().string()))sourceSavedSha_=entry->at("source_sha256");
        history_.Reset(AuthorSnapshot());UpdateAuthorDirty();structureDirty_=true;
        // Import is a saved checkpoint including shared mesh files. Document-
        // only undo cannot undo those files; byte backups live under .dev/.
        const auto retained=result.at("retained_missing").size();
        status_="Imported Blender changes and saved level. "+std::to_string(retained)+" missing Blender objects retained. Previous files backed up under .dev/editor/blender-backups.";
        result.erase("document");
        BeginPreparation("preview");
        return result;
    }
    Json ImportAssetPack(const Json& args)
    {
        if (!args.is_object() || args.size() != 1 || !args.contains("uri") || !args.at("uri").is_string())
            throw std::runtime_error("import_asset_pack requires only a content-relative uri");
        const std::string uri = args.at("uri").get<std::string>();
        if (uri.empty() || uri.size() > 240) throw std::runtime_error("Pack URI must contain 1-240 characters");
        for (const auto& linked : document_.value("asset_packs",Json::array()))
            if (linked==uri) throw std::runtime_error("This asset pack is already linked. Save + Cook refreshes its shared definitions; importing a copy would break that link.");
        const auto stage = queue_/"staging/asset-pack-level.json";
        const auto catalog = queue_/"staging/asset-pack-catalog.json";
        const auto output = queue_/"staging/asset-pack-import.json";
        AtomicWrite(stage,document_.dump(2)+"\n");
        AtomicWrite(catalog,PrefabCatalog().dump(2)+"\n");
        const int code = Run(root_,{L"python",(root_/"tools/asset_pack.py").wstring(),
            L"--level",stage.wstring(),L"--pack",fs::path(uri).wstring(),
            L"--asset-root",(root_/"content").wstring(),L"--catalog",catalog.wstring(),
            L"--output",output.wstring()},queue_/"asset-pack-import.log",10000);
        if (code) throw std::runtime_error(Tail(queue_/"asset-pack-import.log"));
        Json imported = ReadJson(output);
        Json document = imported.at("document"), prefabs = imported.at("prefabs");
        for (const char* group : {"assets","materials"})
            for (const auto& item : document.at(group))
                if (!DefinitionOrigin(item.at("id").get<std::string>()).empty())
                    throw std::runtime_error("Copied definitions conflict with a linked resource: " + item.at("id").get<std::string>());
        const bool changed = document != document_;
        document_ = std::move(document);
        prefabs_=Json::array();
        for (const auto& prefab : prefabs)
            if (DefinitionOrigin(prefab.at("id").get<std::string>()).empty()) prefabs_.push_back(prefab);
        if (selectedPrefab_.empty())
            for (const auto& prefab : prefabs) if (!prefab.contains("enemy_type")) { selectedPrefab_=prefab.at("id"); break; }
        dirty_ = dirty_ || changed;
        status_ = "Asset pack imported. Choose a prefab, place it, and edit XYZ. Save + Cook validates the models and textures.";
        return {{"uri",uri},{"prefabs",PrefabCatalog()},{"dirty",dirty_},{"definitions_changed",changed},{"validation","geometry and textures checked on Save + Cook"}};
    }
    Json AddProp(const Json& args)
    {
        if (!args.is_object()) throw std::runtime_error("add_prop arguments must be an object");
        for (const auto& [key,value] : args.items())
            if (key != "prefab" && key != "id" && key != "position" && key != "rotation" && key != "scale" && key != "loot_highlight")
                throw std::runtime_error("Unsupported prop field: " + key);
        if (args.contains("loot_highlight") && !args.at("loot_highlight").is_boolean())
            throw std::runtime_error("loot_highlight must be a boolean");
        if (!args.contains("prefab") || !args.at("prefab").is_string()) throw std::runtime_error("Choose an imported prefab ID");
        const std::string prefabId = args.at("prefab");
        const auto catalog=PrefabCatalog();
        const auto prefab = std::find_if(catalog.begin(),catalog.end(),[&](const Json& item) { return item.at("id") == prefabId; });
        if (prefab == catalog.end()) throw std::runtime_error("Unknown prefab: " + prefabId + "; import its pack first");
        if (prefab->contains("enemy_type")) throw std::runtime_error("Use Add enemy to place an enemy prefab with gameplay behavior");
        CheckCapacity(1,0);
        size_t models = 0;
        for (const auto& entity : document_.at("entities")) if (entity.contains("model")) ++models;
        if (models >= AuthorLimit("models",128)) throw std::runtime_error("The source profile model limit is reached");
        auto used = UsedIds();
        const std::string id = NewId(args,"id",prefabId,used);
        Json transform = {{"position",PlacementPosition(args)},{"rotation",{0,0,0}},{"scale",prefab->at("scale")}};
        Json patch = Json::object();
        for (const char* field : {"position","rotation","scale"})
            if (args.contains(field)) patch[field] = args.at(field);
        PatchTransform(transform,patch);
        Json entity = {{"id",id},{"kind","static"},{"model",prefab->at("model")},{"material",prefab->at("material")},
            {"transform",transform},{"loot_highlight",args.value("loot_highlight",false)}};
        document_["entities"].push_back(entity);
        StructureChanged(id);
        return {{"entity",entity},{"prefab",prefabId},{"dirty",true},{"preview_refresh_pending",true}};
    }
    static bool DeletableProp(const Json& entity)
    {
        return entity.at("kind") == "static" && entity.contains("model") && !entity.contains("collider");
    }
    Json AddEnemy(const Json& args)
    {
        CheckCapacity(1,1);
        Json source;
        if (args.contains("template_id"))
        {
            const auto* entity = Entity(args.at("template_id").get<std::string>());
            if (!entity || entity->at("kind") != "guard") throw std::runtime_error("template_id must identify an existing enemy");
            source = *entity;
        }
        const std::string typeId=args.value("enemy_type",source.is_null()?newEnemyType_:source.value("enemy_type",std::string("watchman")));
        EnemyType(typeId);
        if (source.is_null() || args.contains("enemy_type"))
        {
            const Json prefab=EnemyPrefab(typeId);
            if (source.is_null()) source={{"kind","guard"},
                {"transform",{{"position",{0,0,0}},{"rotation",{0,0,0}},{"scale",prefab.at("scale")}}}};
            source["model"]=prefab.at("model"); source["material"]=prefab.at("material");
        }
        auto used = UsedIds();
        const std::string id = NewId(args,"id","enemy",used);
        source["id"] = id;
        source["enemy_type"] = typeId;
        source["behavior"] = args.value("behavior",std::string("sentry"));
        if (source.at("behavior") != "sentry") throw std::runtime_error("New enemies start as sentries; author at least two route points before switching to patrol");
        source["patrol"] = Json::array();
        for (const char* key : {"speed","sight_range","hearing_range"}) source.erase(key);
        source["transform"]["position"] = PlacementPosition(args);
        document_["entities"].push_back(source);
        StructureChanged(id);
        return {{"entity",source},{"dirty",true},{"preview_refresh_pending",true}};
    }
    Json DuplicateEnemy(const Json& args)
    {
        const auto* original = Entity(args.at("id").get<std::string>());
        if (!original || original->at("kind") != "guard") throw std::runtime_error("id must identify an existing enemy");
        Json copy = *original;
        auto used = UsedIds();
        const std::string newId = NewId(args,"new_id",copy.at("id").get<std::string>() + "-copy",used);
        const Json oldPosition = copy.at("transform").at("position");
        const Json newPosition = args.contains("position") ? args.at("position") : oldPosition;
        CheckVector(newPosition,"position",-1024,1024);
        copy["id"] = newId;
        copy["transform"]["position"] = newPosition;
        Json waypoints = Json::array(), route = Json::array();
        std::unordered_map<std::string,std::string> replacements;
        for (const auto& ref : copy.value("patrol",Json::array()))
        {
            const std::string oldId = ref.get<std::string>();
            if (!replacements.contains(oldId))
            {
                const auto* originalPoint = Entity(oldId);
                if (!originalPoint || originalPoint->at("kind") != "waypoint") throw std::runtime_error("Cannot duplicate an enemy with a broken patrol reference: " + oldId);
                Json point = *originalPoint;
                const std::string pointId = NewId(Json::object(),"id",newId + "-point",used);
                point["id"] = pointId;
                for (size_t axis = 0; axis < 3; ++axis)
                    point["transform"]["position"][axis] = point.at("transform").at("position").at(axis).get<float>() + newPosition[axis].get<float>() - oldPosition[axis].get<float>();
                CheckVector(point.at("transform").at("position"),"Copied waypoint position",-1024,1024);
                waypoints.push_back(point);
                replacements[oldId] = pointId;
            }
            route.push_back(replacements.at(oldId));
        }
        copy["patrol"] = route;
        CheckCapacity(1 + waypoints.size(),1);
        document_["entities"].push_back(copy);
        for (const auto& point : waypoints) document_["entities"].push_back(point);
        StructureChanged(newId);
        return {{"entity",copy},{"created_waypoints",waypoints},{"dirty",true},{"preview_refresh_pending",true}};
    }
    Json AddWaypoint(const Json& args)
    {
        CheckCapacity(1,0);
        auto used = UsedIds();
        const std::string id = NewId(args,"id","waypoint",used);
        Json point = {{"id",id},{"kind","waypoint"},
            {"transform",{{"position",PlacementPosition(args)},{"rotation",{0,0,0}},{"scale",{1,1,1}}}}};
        document_["entities"].push_back(point);
        StructureChanged(id);
        return {{"entity",point},{"dirty",true},{"preview_refresh_pending",true}};
    }
    Json DeleteEntity(const Json& args)
    {
        ObserveDocument();
        const std::string id = args.at("id");
        const auto* entity = Entity(id);
        if (!entity || (entity->at("kind") != "guard" && entity->at("kind") != "waypoint" && !DeletableProp(*entity)))
            throw std::runtime_error("Only enemies, unused waypoints and non-colliding static props can be deleted in Room Workshop");
        for (const auto& candidate : document_.at("entities"))
            for (const auto& ref : candidate.value("patrol",Json::array()))
                if (ref == id) throw std::runtime_error("Waypoint is used by " + candidate.at("id").get<std::string>() + "; remove it from that route first");
        Json candidate=document_,partition=streamDraft_;
        auto& entities = candidate["entities"];
        entities.erase(std::remove_if(entities.begin(),entities.end(),[&](const Json& item) { return item.at("id") == id; }),entities.end());
        PruneRegionHomes(partition,{id});
        document_=std::move(candidate);streamDraft_=std::move(partition);
        history_.Commit(AuthorSnapshot(),"delete_entity");
        const auto& savedEntities=document_.at("entities");
        StructureChanged(savedEntities.empty() ? "" : savedEntities[0].at("id").get<std::string>());
        return {{"deleted",id},{"dirty",true},{"preview_refresh_pending",true}};
    }
    void CheckEnemy(const Json& entity)
    {
        if (entity.at("kind") != "guard") return;
        EnemyType(entity.value("enemy_type",std::string("watchman")));
        const std::string behavior = entity.value("behavior",std::string("patrol"));
        if (behavior != "patrol" && behavior != "sentry") throw std::runtime_error("behavior must be patrol or sentry");
        const Json route = entity.value("patrol",Json::array());
        if (!route.is_array() || route.size() > 32 || (behavior == "patrol" && route.size() < 2))
            throw std::runtime_error("Patrol behavior requires 2-32 points. Choose Sentry while building a new route.");
        for (const auto& ref : route)
        {
            if (!ref.is_string()) throw std::runtime_error("Route entries must be waypoint IDs");
            const auto* point = Entity(ref.get<std::string>());
            if (!point || point->at("kind") != "waypoint") throw std::runtime_error("Unknown waypoint: " + ref.get<std::string>());
        }
        for (const char* key : {"speed","sight_range","hearing_range"})
            if (entity.contains(key))
            {
                const auto& value = entity.at(key);
                const bool speed = std::string(key) == "speed";
                if (!value.is_number() || !std::isfinite(value.get<float>()) || value.get<float>() < (speed ? .05f : .1f) || value.get<float>() > (speed ? 4.f : 128.f))
                    throw std::runtime_error(std::string(key) + (speed ? " must be 0.05-4" : " must be 0.1-128"));
            }
    }
    bool HasMaterialUVs(const Json& entity) const
    {
        if (!report_.contains("material_uvs") || !entity.contains("model")) return true;
        const std::string model = entity.at("model");
        return report_.at("material_uvs").value(model,true);
    }
    void SetEntity(const Json& args)
    {
        const std::string id = args.at("id");
        Json* entity = Entity(id);
        if (!entity) throw std::runtime_error("Unknown object ID: " + id);
        const auto& patch = args.at("patch");
        if (!patch.is_object()) throw std::runtime_error("patch must be an object");
        static const std::set<std::string> allowed{"transform","speed","sight_range","hearing_range","enemy_type","behavior","radius","intensity","target","patrol","color","loot_highlight"};
        Json candidate = *entity;
        for (const auto& [key,value] : patch.items())
        {
            if (key == "material")
            {
                if (!candidate.contains("model") || !value.is_string())
                    throw std::runtime_error("Choose a material ID on a rendered object");
                const auto definitions = ResolvedDefinitions("materials");
                const auto found = std::find_if(definitions.begin(),definitions.end(),
                    [&](const Json& material){ return material.at("id")==value; });
                if (found == definitions.end()) throw std::runtime_error("Unknown material ID");
                if (found->contains("texture") && !HasMaterialUVs(candidate))
                    throw std::runtime_error("This mesh needs UV coordinates on every corner to use a texture");
                candidate[key] = value;
                continue;
            }
            if (key == "loot_highlight")
            {
                if (candidate.at("kind") != "static" || !candidate.contains("model") || !value.is_boolean())
                    throw std::runtime_error("loot_highlight requires a boolean on a static model prop");
                candidate[key] = value;
                continue;
            }
            const bool lightColor = key == "color" && candidate.at("kind") == "light";
            const bool enemyProperty = candidate.at("kind") == "guard" &&
                (key == "enemy_type" || key == "behavior" || key == "patrol" || key == "speed" || key == "sight_range" || key == "hearing_range");
            if (!allowed.contains(key) || (!candidate.contains(key) && !lightColor && !enemyProperty)) throw std::runtime_error("Unsupported property for object: " + key);
            if (key == "transform") { PatchTransform(candidate[key],value); continue; }
            if (enemyProperty && value.is_null() && (key == "speed" || key == "sight_range" || key == "hearing_range"))
            { candidate.erase(key); continue; }
            if (lightColor) CheckVector(value,"Light RGB",0,1);
            else if (key == "enemy_type" || key == "behavior") { if (!value.is_string()) throw std::runtime_error(key + " must be a string"); }
            else if (key == "target") { if (!value.is_string()) throw std::runtime_error("target must be an ID"); }
            else if (key == "patrol")
            {
                if (!value.is_array() || value.size() > 32 ||
                    !std::all_of(value.begin(), value.end(), [](const Json& ref) { return ref.is_string(); }))
                    throw std::runtime_error("patrol must contain at most 32 waypoint IDs");
            }
            else if (!value.is_number() || !std::isfinite(value.get<float>())) throw std::runtime_error("Tuning value must be finite");
            if (key == "intensity" && (value.get<float>() < 0 || value.get<float>() > 16))
                throw std::runtime_error("Light intensity must be between 0 and 16");
            candidate[key] = value;
        }
        if (candidate.at("kind")=="guard" && patch.contains("enemy_type") && UsesTypeVisual(*entity))
        {
            const auto prefab=EnemyPrefab(candidate.at("enemy_type"));
            candidate["model"]=prefab.at("model");
            if (!patch.contains("material")) candidate["material"]=prefab.at("material");
        }
        CheckEnemy(candidate);
        if (candidate.value("model",std::string())!=entity->value("model",std::string()) ||
            candidate.value("material",std::string())!=entity->value("material",std::string())) structureDirty_=true;
        *entity = candidate;
        selected_ = id;
        dirty_ = true;
        PushTransform(id);
    }
    static Json DefaultEnvironment()
    {
        return {{"ambient",{.012,.018,.03}},{"moon_direction",{-.35,.8,.4}},
            {"moon_color",{.42,.60,1.0}},{"moon_intensity",.55},
            {"fog_color",{.025,.045,.08}},{"fog_near",18.0},{"fog_far",45.0},
            {"sky_top",{.008,.015,.04}},{"sky_bottom",{.04,.065,.11}},{"exposure",1.0}};
    }
    void SetEnvironment(const Json& patch)
    {
        if (!patch.is_object()) throw std::runtime_error("Environment patch must be an object");
        Json candidate = document_.value("environment",DefaultEnvironment());
        for (const auto& [key,value] : patch.items())
        {
            if (key == "moon_direction")
            {
                CheckVector(value,key,-1,1);
                if (glm::dot(Vector(value),Vector(value)) <= .0001f) throw std::runtime_error("Moon direction must have a nonzero length greater than 0.01");
            }
            else if (key == "ambient" || key == "moon_color" || key == "fog_color" || key == "sky_top" || key == "sky_bottom")
                CheckVector(value,key,0,1);
            else if (key == "moon_intensity" || key == "exposure" || key == "fog_near" || key == "fog_far")
            {
                const float minimum = key == "exposure" ? .05f : 0;
                const float maximum = key == "moon_intensity" ? 16 : key == "exposure" ? 8 : 1024;
                if (!value.is_number() || !std::isfinite(value.get<float>()) || value.get<float>() < minimum || value.get<float>() > maximum)
                    throw std::runtime_error("Invalid environment value: " + key);
            }
            else throw std::runtime_error("Unknown environment field: " + key);
            candidate[key] = value;
        }
        if (candidate.at("fog_far").get<float>() <= candidate.at("fog_near").get<float>())
            throw std::runtime_error("Fog far distance must exceed fog near distance");
        document_["environment"] = candidate;
        dirty_ = true;
    }
    Json* Material(const std::string& id)
    {
        for (auto& material : document_["materials"]) if (material["id"] == id) return &material;
        return nullptr;
    }
    bool RenderAA() const
    {
        return document_.value("render_settings",Json::object()).value("hardware_aa",false);
    }
    std::string TextureDetailHint(const Json& material) const
    {
        if (!material.value("detail",false) || !material.contains("texture")) return {};
        if (!report_.value("playable",true)) return "Extra detail is available on standalone ROM levels.";
        const auto& texture = material.at("texture");
        if (texture.value("format","RGBA16")!="RGBA16") return "Resident only. Choose RGBA16 for extra detail.";
        if (material.at("color")[3]!=1) return "Resident only. Set surface alpha to 1 for extra detail.";
        const std::string id = material.at("id");
        if (!report_.contains("detail_advice") || !report_.at("detail_advice").contains(id) || dirty_)
            return "Save + Cook checks the source image and reports the extra resolution here.";
        const auto& advice = report_.at("detail_advice").at(id);
        const std::string status = advice.at("status");
        if (status=="streamed")
        {
            const auto& size = advice.at("size");
            return "Near detail for static meshes: " + std::to_string(size[0].get<int>()) + " x " +
                   std::to_string(size[1].get<int>()) + " (4 KiB page).";
        }
        if (status=="no_static_uvs") return "Resident only. Apply this to a static mesh with UVs.";
        if (status=="nonopaque") return "Resident only. The source and all uses of this texture must be opaque.";
        if (status=="no_larger_fit") return "Resident only. Use a larger source or reduce the resident size to 32 x 32 or less.";
        return "Resident only. No additional detail survives conversion to RGBA16.";
    }
    void SetRenderSettings(const Json& patch)
    {
        if (!patch.is_object() || patch.size()!=1 || !patch.contains("hardware_aa") || !patch.at("hardware_aa").is_boolean())
            throw std::runtime_error("Expected hardware_aa as a boolean");
        document_["render_settings"]["hardware_aa"] = patch.at("hardware_aa");
        dirty_ = true;
    }
    Json MakeMaterialUnique(const Json& args)
    {
        const std::string id = args.at("id");
        Json* entity = Entity(id);
        if (!entity || !entity->contains("material")) throw std::runtime_error("Select an object with a material");
        const Json definitions = ResolvedDefinitions("materials");
        if (definitions.size() >= AuthorLimit("materials",64)) throw std::runtime_error("Material limit reached");
        for (auto copy : definitions)
            if (copy.at("id") == entity->at("material"))
            {
                auto used = UsedIds();
                for (const auto& prefab : PrefabCatalog()) used.insert(prefab.at("id").get<std::string>());
                copy["id"] = NewId(args,"material",id+"-surface",used);
                document_.at("materials").push_back(copy);
                (*entity)["material"] = copy.at("id");
                structureDirty_ = dirty_ = true;
                return copy;
            }
        throw std::runtime_error("Unresolved material on " + id);
    }
    void SetMaterial(const Json& args)
    {
        const std::string id = args.at("id");
        const auto origin=DefinitionOrigin(id);
        if (!origin.empty()) throw std::runtime_error("Shared material is read-only here: " + origin + ". Edit the shared resource, then Save + Cook to refresh.");
        Json* material = Material(id);
        if (!material) throw std::runtime_error("Unknown material: " + id);
        const auto& patch = args.at("patch");
        if (!patch.is_object()) throw std::runtime_error("Material patch must be an object");
        Json candidate = *material;
        for (const auto& [key,value] : patch.items())
        {
            if (key == "emissive") CheckVector(value,"Emission RGB",0,1);
            else if (key == "color")
            {
                if (!value.is_array() || value.size() != 4) throw std::runtime_error("Material color must contain RGBA");
                for (const auto& channel : value)
                    if (!channel.is_number() || !std::isfinite(channel.get<float>()) || channel.get<float>() < 0 || channel.get<float>() > 1)
                        throw std::runtime_error("Material RGBA channels must be in 0..1");
            }
            else if (key == "finish")
            {
                if (value!="matte" && value!="brass" && value!="steel")
                    throw std::runtime_error("Choose matte, brass or steel");
            }
            else if (key == "polish")
            {
                if (!value.is_number() || !std::isfinite(value.get<double>()) || value.get<double>()<0 || value.get<double>()>1)
                    throw std::runtime_error("Polish must be in 0..1");
            }
            else if (key == "detail" || key == "double_sided")
            {
                if (!value.is_boolean()) throw std::runtime_error(key+" must be a boolean");
            }
            else if (key == "texture")
            {
                if (value.is_null()) { candidate.erase(key); if (!patch.contains("detail")) candidate.erase("detail"); continue; }
                if (!value.is_object() || !value.contains("uri") || !value.at("uri").is_string())
                    throw std::runtime_error("Texture requires a content-relative URI, width, height and format");
                TextureFootprint(value);
            }
            else throw std::runtime_error("Unsupported material field: " + key);
            candidate[key] = value;
        }
        if (candidate.value("detail",false) && !candidate.contains("texture"))
            throw std::runtime_error("Extra detail requires a texture");
        if (candidate != *material && (patch.contains("finish") || patch.contains("polish") ||
            (patch.contains("color") && candidate.value("finish","matte")!="matte"))) structureDirty_ = true;
        if (candidate != *material && patch.contains("texture"))
        {
            if (candidate.contains("texture"))
                for (const auto& row : document_.at("entities"))
                    if (row.value("material","")==id && !HasMaterialUVs(row))
                        throw std::runtime_error("A shared object has no UVs. Make this material unique first.");
            for (const auto& light : document_.value("projectors",Json::array()))
                if (light.value("texture","")==id)
                {
                    if (!candidate.contains("texture"))
                        throw std::runtime_error("Choose another window pattern before removing its texture.");
                    structureDirty_=true;
                }
            structureDirty_=true;
        }
        *material = candidate;
        dirty_ = true;
    }
    void SetPreviewTransform(const Json& args)
    {
        const std::string sourceId = args.at("id");
        auto* entity = Entity(sourceId);
        if (!entity || !scene_) throw std::runtime_error("Unknown preview object");
        Json transform = entity->at("transform");
        PatchTransform(transform,args.at("transform"));
        for (const auto& [id, name] : previewIds_)
            if (name == sourceId && scene_->alive[id])
            {
                scene_->transforms[id] = PreviewTransform(transform);
                scene_->renderablesDirty = true;
                // Exercise exactly the same round trip as a stock viewport gizmo.
                SyncPreviewTransforms();
                return;
            }
        throw std::runtime_error("Preview object is unavailable; recook the scene");
    }
    void LoadAudio()
    {
        const auto manifest = root_/"content/audio_budget.json";
        const auto report = root_/"build/generated/audio_memory_report.json";
        if (fs::exists(manifest)) audioConfig_ = audioDraft_ = ReadJson(manifest);
        if (fs::exists(report)) audioReport_ = ReadJson(report);
        if (!audioReport_.empty() && audioReport_.contains("scenarios") && !audioReport_["scenarios"].empty())
        {
            const auto& scenarios = audioReport_["scenarios"];
            if (!std::any_of(scenarios.begin(),scenarios.end(),[this](const Json& item) { return item.at("id") == audioScenario_; }))
                audioScenario_ = scenarios[0].at("id");
        }
    }
    Json AudioState() const
    {
        return {{"status","planning_only"},{"config",audioConfig_},{"report",audioReport_},
                {"selected_scenario_id",audioScenario_},{"draft_dirty",audioConfig_!=audioDraft_},{"message",audioStatus_}};
    }
    static void PatchAudio(Json& config, const Json& patch)
    {
        if (!patch.is_object()) throw std::runtime_error("Audio patch must be an object");
        const std::unordered_map<std::string,std::set<std::string>> allowed{
            {"output",{"sample_rate_hz","buffer_frames","buffer_count"}},
            {"budget",{"ram_bytes"}},
            {"buffer_pool",{"decoded_bytes","decoder_workspace_bytes","channel_capacity"}},
            {"allowances",{"runtime_bytes","allocator_bytes","unmeasured_bytes","reserve_bytes"}}};
        for (const auto& [group,fields] : patch.items())
        {
            if (group == "budget" && fields.is_null()) { config[group] = nullptr; continue; }
            if (!allowed.contains(group) || !fields.is_object()) throw std::runtime_error("Unsupported audio group: "+group);
            if (group == "budget" && config[group].is_null())
                config[group] = {{"status","illustrative"},{"note","Editable planning envelope; not an approved project allocation."}};
            for (const auto& [name,value] : fields.items())
            {
                if (!allowed.at(group).contains(name) || !value.is_number_integer() || value.get<int64_t>() < 0 || value.get<int64_t>() > 8388608)
                    throw std::runtime_error("Audio values must be bounded nonnegative integers; unsupported field: "+name);
                config[group][name] = value;
            }
        }
    }
    void RecalculateAudio(const Json& candidate, bool save)
    {
        if (!save && audioDraft_ != audioConfig_) throw std::runtime_error("Unapplied audio changes; Apply or Discard draft before recalculating the saved plan");
        const auto stage = queue_/"staging/audio_budget.json";
        const auto output = queue_/"staging/audio_memory_report.json";
        AtomicWrite(stage,candidate.dump(2)+"\n");
        const int result = Run(root_,{L"python",(root_/"tools/estimate_audio.py").wstring(),L"--manifest",stage.wstring(),L"--output",output.wstring()},queue_/"audio-estimate.log",10000);
        if (result) throw std::runtime_error("Audio estimate failed; saved plan preserved.\n"+Tail(queue_/"audio-estimate.log"));
        const auto report = ReadJson(output);
        if (report.value("schema_version",0)!=1 || report.value("status","")!="planning_only")
            throw std::runtime_error("Unsupported audio report schema");
        if (save)
        {
            if (ReadJson(root_/"content/audio_budget.json") != audioConfig_)
                throw std::runtime_error("Audio manifest changed outside the editor; Discard draft, then Recalculate saved plan before applying changes");
            AtomicWrite(root_/"content/audio_budget.json",candidate.dump(2)+"\n");
        }
        AtomicWrite(root_/"build/generated/audio_memory_report.json",report.dump(2)+"\n");
        audioConfig_ = audioDraft_ = candidate;
        audioReport_ = report;
        audioStatus_ = save ? "Planning assumptions saved and recalculated. No ROM or runtime allocation changed." : "Recalculated saved planning assumptions.";
    }
    void PollCommands()
    {
        // Snapshot paths before consuming requests. A live Windows directory
        // iterator can expose the same entry twice when files are removed;
        // an asynchronous capture has no response yet on that second visit.
        std::set<fs::path> requests;
        for (const auto& entry : fs::directory_iterator(queue_/"requests"))
        {
            if (!entry.is_regular_file() || entry.path().extension() != ".json") continue;
            requests.insert(entry.path());
            if (requests.size()>=8) break;
        }
        for (const auto& path : requests)
        {
            const std::string id = path.stem().string();
            if (id.size() != 32 || id.find_first_not_of("0123456789abcdef") != std::string::npos) continue;
            if (fs::exists(queue_/"responses"/(id+".json"))) { fs::remove(path); continue; }
            if (id==captureId_ || id==jobId_ || id==actionRequestId_ || id==projectStatusRequest_) continue;
            try
            {
                if (fs::file_size(path) > 65536) throw std::runtime_error("Request exceeds 64 KiB");
                const Json request = ReadJson(path);
                if (request.at("id") != id) throw std::runtime_error("Request ID mismatch");
                const double now = std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count();
                if (request.at("expires_at").get<double>() < now) throw std::runtime_error("Request expired without execution");
                const std::string op = request.at("op");
                if(preparation_.valid()&&op!="inspect"&&op!="get_layout"&&op!="get_animation"&&op!="get_audio_memory"&&op!="get_project_status"&&op!="get_render_diagnostics"&&op!="select_resource_witness")continue;
                if(op=="get_project_status"&&projectStatusJob_.valid())continue;
                fs::remove(path);
                const Json args = request.value("args",Json::object());
                SyncStreamBoundsHandle();
                if(!engine_.IsEditorInteractionActive())ObserveDocument();
                if (op == "inspect") { Respond(id,true,{{"document",document_},{"source",source_.string()},{"output",output_.string()},{"scene_path",scenePath_},{"catalog",dl64::CatalogSummary(catalog_)},{"pending_action",pendingAction_},{"dirty",dirty_},{"busy",Busy()},{"status",status_},{"report",report_},{"stream_cook_report",streamCookReport_},{"stream_cook_report_path",streamCookReportPath_.string()},{"enemy_types",EnemyTypes()},{"prefabs",PrefabCatalog()},{"frame",frame_},{"preparing",preparationKind_},{"last_preparation",lastPreparation_},{"preview_refresh_pending",structureDirty_},{"audio",AudioState()},{"animation",AnimationState()},{"play",NativeState()},{"stream_preview",StreamPreviewState()},{"stream_bounds_handle",StreamBoundsState()},{"project_status",ProjectStatusState()},{"selection",selection_},{"history",{{"can_undo",history_.CanUndo()},{"can_redo",history_.CanRedo()}}}}); continue; }
                if (op == "get_audio_memory") { Respond(id,true,AudioState()); continue; }
                if (op == "get_animation") { Respond(id,true,AnimationState()); continue; }
                if (op == "get_layout") { Respond(id,true,Layout()); continue; }
#ifdef LE_BUI
                if (op == "set_area_editor" || op == "split_area" || op == "join_areas") {
                    Respond(id,true,NativeAreaCommand(op,args));continue;
                }
                if (op == "get_level_performance") { Respond(id,true,LevelPerformance()); continue; }
                if (op == "set_performance_overlay") {
                    SetPerformanceOverlay(args);
                    Respond(id,true,LevelPerformance()); continue;
                }
                if (op == "benchmark_level") { BeginLevelBenchmark(args.value("all_starts",true),id); continue; }
#endif
                if(op=="get_project_status") {
                    if(args.contains("include_doctor")&&!args.at("include_doctor").is_boolean())throw std::runtime_error("include_doctor must be a boolean");
                    RefreshProjectStatus(id,args.value("include_doctor",true));continue;
                }
                if(op=="get_render_diagnostics"){Respond(id,true,RenderDiagnostics(true));continue;}
                if (op == "get_streaming") { Respond(id,true,StreamCommand(op,args)); continue; }
                if(op=="start_stream_preview"||op=="stop_stream_preview"||op=="inspect_stream_preview"||op=="step_stream_preview"||op=="set_stream_preview_camera"||op=="set_stream_preview_transport"||op=="select_stream_preview") {Respond(id,true,StreamPreviewCommand(op,args));continue;}
                if(op=="select_stream_bounds"||op=="move_stream_bounds"||op=="clear_stream_bounds") {Respond(id,true,StreamBoundsCommand(op,args));continue;}
                if (op == "set_panel") {
                    const std::string name=args.at("name");
#ifdef LE_BUI
                    if(!NativePanelAvailable(name))
                        throw std::runtime_error("Panel unavailable in the current workspace: "+name);
#endif
                    ShowPanel(name,args.value("visible",true)); Respond(id,true,Layout()); continue;
                }
                if (op == "reset_layout") { ResetWorkspace(); Respond(id,true,{{"scheduled",true}}); continue; }
                if (op=="keep_test_start") { Respond(id,true,KeepTestStart(args)); continue; }
                if (op=="inspect_scene"||op=="query_play"||op=="set_play_debug"||op=="inspect_play"||op=="get_play_trace"||op=="export_replay"||op=="stop_play"||op=="pause_play"||op=="restart_play"||op=="set_play_input"||op=="step_play"||op=="replay_play"||op=="start_play") {
                    if(Busy())throw std::runtime_error("Editor build is busy");
                    Respond(id,true,NativeCommand(op,args));continue;
                }
                if(engine_.IsPlaying()&&op!="capture"&&op!="quit")throw std::runtime_error("Stop native Play before authoring changes");
                if (Busy()) throw std::runtime_error("Editor build is busy; inspect remains available");
                if (!pendingAction_.empty()) throw std::runtime_error("A level action needs attention; inspect remains available");
                if(op=="delete_test_start"){Respond(id,true,DeleteTestStart(args.at("id")));continue;}
                if(op=="refresh_render_diagnostics"){RefreshDraft();Respond(id,true,RenderDiagnostics(true));}
                else if(op=="select_resource_witness")Respond(id,true,SelectResourceWitness(args));
                else if(op=="pick_editor") {
                    CheckVector(args.at("from"),"from",-10000,10000);CheckVector(args.at("to"),"to",-10000,10000);
                    const auto from=Vector(args.at("from")),delta=Vector(args.at("to"))-from;
                    if(glm::length(delta)<.00001f)throw std::runtime_error("Pick ray must have a direction");
                    const auto hit=engine_.PickEditorEntity(Ray{from,glm::normalize(delta)});
                    Respond(id,true,{{"entity_id",hit?Json(*hit):Json(nullptr)},
                        {"source_id",hit&&previewIds_.contains(*hit)?Json(previewIds_.at(*hit)):Json(nullptr)}});
                }
                else if (op == "quit")
                {
                    if (dirty_ || audioDraft_ != audioConfig_) throw std::runtime_error("Unsaved scene or planning changes; save/apply or discard before closing");
                    Respond(id,true,{{"closing",true}}); engine_.RequestExit();
                }
                else if (op=="list_levels") { RefreshLevels(); Respond(id,true,catalog_); }
                else if (op=="open_level" || op=="create_level" || op=="duplicate_level" || op=="delete_level" || op=="update_level")
                {
                    Json action=args;
                    action["op"]=op=="open_level"?"open":op=="create_level"?"create":op=="duplicate_level"?"duplicate":op=="delete_level"?"delete":"update";
                    if (action.contains("discard")) throw std::runtime_error("Discard requires the editor's explicit unsaved-changes dialog");
                    if (op=="delete_level" && !action.value("confirmed",false)) throw std::runtime_error("Deleting a level requires confirmed: true; its saved source is archived");
                    QueueAction(action,id);
                }
                else if (op=="play_level" || op=="play_menu")
                {
                    if (audioDraft_!=audioConfig_) throw std::runtime_error("Apply or discard audio planning changes before playing");
                    const std::string preset=args.value("start_preset",std::string("default"));
                    bool found=preset=="default";
                    for (const auto& start : document_.value("test_starts",Json::array())) if (start.at("id")==preset) found=true;
                    if (!found) throw std::runtime_error("Unknown test start");
                    testStart_=preset; Save(true,id,op=="play_menu"?"menu":"level");
                }
                else if(op=="drop_selection"||op=="save_prefab"||op=="place_prefab"||op=="add_game_object"||op=="set_game_object"||op=="undo"||op=="redo"||op=="add_blockout"||op=="add_floor"||op=="select_entities"||op=="transform_selection"||op=="group_entities"||op=="duplicate_entities"||op=="delete_entities"||op=="refresh_preview")Respond(id,true,AuthorCommand(op,args));
                else if(op=="assign_region"||op=="set_region"||op=="set_streaming"||op=="fit_region_bounds"||op=="add_transition"||op=="set_transition"||op=="delete_transition"||op=="create_region"||op=="rename_region"||op=="duplicate_region"||op=="delete_region"||op=="add_transition_pair")Respond(id,true,StreamCommand(op,args));
                else if (op == "set_entity") { SetEntity(args); Respond(id,true,{{"entity",*Entity(args.at("id"))},{"dirty",true},{"validation","pending save"}}); }
                else if (op == "import_blender_scene") Respond(id,true,ImportBlenderScene(args));
                else if (op == "import_asset_pack") Respond(id,true,ImportAssetPack(args));
                else if (op == "add_prop") Respond(id,true,AddProp(args));
                else if (op == "add_enemy") Respond(id,true,AddEnemy(args));
                else if (op == "duplicate_enemy") Respond(id,true,DuplicateEnemy(args));
                else if (op == "add_waypoint") Respond(id,true,AddWaypoint(args));
                else if (op == "delete_entity") Respond(id,true,DeleteEntity(args));
                else if (op=="add_projector" || op=="set_projector" || op=="select_projector" || op=="delete_projector")
                    Respond(id,true,ProjectorCommand(op,args));
                else if (op == "set_environment") { SetEnvironment(args.at("patch")); Respond(id,true,{{"environment",document_["environment"]},{"dirty",true},{"validation","pending save"}}); }
                else if (op == "set_material") { SetMaterial(args); Respond(id,true,{{"material",*Material(args.at("id"))},{"dirty",true},{"validation","pending save"}}); }
                else if (op == "make_material_unique") Respond(id,true,{{"material",MakeMaterialUnique(args)},{"dirty",true}});
                else if (op == "set_render_settings") { SetRenderSettings(args.at("patch")); Respond(id,true,{{"render_settings",document_.at("render_settings")},{"dirty",true}}); }
                else if (op == "set_preview_transform") { SetPreviewTransform(args); Respond(id,true,{{"entity",*Entity(args.at("id"))},{"dirty",dirty_}}); }
                else if (op == "set_animation") { SetAnimation(args); Respond(id,true,AnimationState()); }
                else if (op == "focus_character") { FocusCharacter(args.at("id").get<std::string>()); Respond(id,true,AnimationState()); }
                else if (op == "set_audio_config")
                {
                    if (audioConfig_.empty()) throw std::runtime_error("Audio planning manifest is missing");
                    if (args.contains("patch") && audioDraft_ != audioConfig_)
                        throw std::runtime_error("Unapplied audio draft; Apply or Discard draft before a config patch");
                    std::string nextScenario = audioScenario_;
                    if (args.contains("scenario_id"))
                    {
                        const std::string scenario = args.at("scenario_id");
                        const auto& scenarios = audioReport_.at("scenarios");
                        if (!std::any_of(scenarios.begin(),scenarios.end(),[&](const Json& item) { return item.at("id")==scenario; }))
                            throw std::runtime_error("Unknown audio scenario");
                        nextScenario = scenario;
                    }
                    if (args.contains("patch"))
                    {
                        Json candidate = audioConfig_;
                        PatchAudio(candidate,args.at("patch"));
                        RecalculateAudio(candidate,true);
                    }
                    audioScenario_ = nextScenario;
                    Respond(id,true,AudioState());
                }
                else if (op == "recalculate_audio") { RecalculateAudio(ReadJson(root_/"content/audio_budget.json"),false); Respond(id,true,AudioState()); }
                else if (op == "save" || op == "build") Save(op == "build", id);
                else if (op == "capture")
                {
                    if (!captureId_.empty()) throw std::runtime_error("Capture already pending");
                    captureEditor_ = args.value("editor",false);
                    captureId_ = id; captureFrame_ = frame_ + 3;
                }
                else if (op == "reload")
                {
                    QueueAction({{"op","open"},{"file",source_.filename().string()}},id);
                }
                else throw std::runtime_error("Unknown operation");
            }
            catch (const std::exception& error)
            {
                Respond(id,false,{{"error",error.what()}});
                std::error_code ignored; fs::remove(path,ignored);
            }
        }
    }
#ifndef LE_BUI
    static ImU32 MarkerColor(const std::string& kind)
    {
        if (kind=="guard") return IM_COL32(239,90,75,255);
        if (kind=="spawn") return IM_COL32(67,212,225,255);
        if (kind=="objective") return IM_COL32(255,210,73,255);
        if (kind=="control") return IM_COL32(84,224,139,255);
        if (kind=="light") return IM_COL32(246,174,65,255);
        return IM_COL32(197,190,232,255);
    }
#endif

#ifndef LE_BUI
    void DrawLevels()
    {
        if (panels_.at("Levels")) {
        if (BeginPanel("Levels"))
        {
            ImGui::BeginDisabled(Busy() || !pendingAction_.empty());
            if (ImGui::Button("Refresh")) try { RefreshLevels(); } catch (const std::exception& e) { status_=e.what(); }

            ImGui::BeginChild("Level list",ImVec2(0,230),ImGuiChildFlags_Borders);
            for (const auto& level : catalog_.at("levels"))
            {
                const std::string file=level.at("file"), title=LevelLabel(level.at("title"));
                const bool current=file==source_.filename().string();
                const std::string label=(current?"> ":"")+title+(current&&dirty_?" *":"")+"##"+file;
                if (ImGui::Selectable(label.c_str(),browserLevel_==file,ImGuiSelectableFlags_AllowDoubleClick))
                {
                    browserLevel_=file;
                    if (ImGui::IsMouseDoubleClicked(0)) try { QueueAction({{"op","open"},{"file",file}}); } catch (const std::exception& e) { status_=e.what(); }
                }
                if (ImGui::IsItemHovered()) ImGui::SetTooltip("%s",file.c_str());
            }
            ImGui::EndChild();
            const auto* selected=LevelEntry(browserLevel_);
            if (ImGui::Button("New level")) { newDuplicate_=false; showNew_=true; }
            ImGui::SameLine();
            ImGui::BeginDisabled(!selected);
            if (ImGui::Button("Duplicate")) { newDuplicate_=true; showNew_=true; }
            if (ImGui::Button("Open")) try { QueueAction({{"op","open"},{"file",browserLevel_}}); } catch (const std::exception& e) { status_=e.what(); }
            ImGui::SameLine(); if (ImGui::Button("Delete")) showDelete_=true;
            if (selected)
            {
                ImGui::TextWrapped("%s",browserLevel_.c_str());
                bool included=selected->at("in_bundle");
                if (ImGui::Checkbox("Include in game menu",&included))
                    try { QueueAction({{"op","update"},{"file",browserLevel_},{"in_bundle",included}}); } catch (const std::exception& e) { status_=e.what(); }
            }
            ImGui::EndDisabled();
            ImGui::Separator();
            ImGui::TextWrapped("Editing: %s",source_.filename().string().c_str());
            char title[81]{};
            const auto currentTitle=document_.at("title").get<std::string>();
            std::copy_n(currentTitle.data(),std::min(currentTitle.size(),sizeof(title)-1),title);
            ImGui::SetNextItemWidth(-1);
            if (ImGui::InputText("##Level title",title,sizeof(title))) { document_["title"]=title; dirty_=true; }
            ImGui::TextDisabled("Level title (Save + Cook to apply)");
            ImGui::EndDisabled();
        }
        ImGui::End();
        }
        if (showNew_) { ImGui::OpenPopup("Create level"); showNew_=false; }
        if (ImGui::BeginPopupModal("Create level",nullptr,ImGuiWindowFlags_AlwaysAutoResize))
        {
            ImGui::TextUnformatted(newDuplicate_?"Duplicate the selected saved level":"Start with a small playable room");
            ImGui::InputText("Source name",newName_,sizeof(newName_));
            ImGui::InputText("Title",newTitle_,sizeof(newTitle_));
            ImGui::Checkbox("Include in game menu",&newInBundle_);
            if (ImGui::Button("Create"))
            {
                try
                {
                    Json action{{"op",newDuplicate_?"duplicate":"create"},{"name",newName_},{"title",newTitle_},{"in_bundle",newInBundle_}};
                    if (newDuplicate_) action["file"]=browserLevel_;
                    QueueAction(action); ImGui::CloseCurrentPopup();
                }
                catch (const std::exception& e) { status_=e.what(); }
            }
            ImGui::SameLine(); if (ImGui::Button("Cancel")) ImGui::CloseCurrentPopup();
            ImGui::EndPopup();
        }
        if (showDelete_) { ImGui::OpenPopup("Delete level?"); showDelete_=false; }
        if (ImGui::BeginPopupModal("Delete level?",nullptr,ImGuiWindowFlags_AlwaysAutoResize))
        {
            ImGui::Text("Delete %s?",browserLevel_.c_str());
            ImGui::TextUnformatted("Remove this level from the project and game menu.\nA recoverable copy goes to .dev/editor/deleted-levels.\nShared models and textures are kept.");
            if (ImGui::Button("Delete level"))
                try { QueueAction({{"op","delete"},{"file",browserLevel_}}); ImGui::CloseCurrentPopup(); } catch (const std::exception& e) { status_=e.what(); }
            ImGui::SameLine(); if (ImGui::Button("Cancel")) ImGui::CloseCurrentPopup();
            ImGui::EndPopup();
        }
        if (showUnsaved_) { ImGui::OpenPopup("Unsaved changes"); showUnsaved_=false; }
        if (ImGui::BeginPopupModal("Unsaved changes",nullptr,ImGuiWindowFlags_AlwaysAutoResize))
        {
            ImGui::Text("Save changes to %s before continuing?",source_.filename().string().c_str());
            if (audioDraft_!=audioConfig_) ImGui::TextUnformatted("Audio planning changes will also be applied or discarded.");
            if (ImGui::Button("Save and continue"))
            {
                try
                {
                    if (audioDraft_!=audioConfig_) RecalculateAudio(audioDraft_,true);
                    Save(false); continueAfterSave_=true; ImGui::CloseCurrentPopup();
                }
                catch (const std::exception& e) { status_=e.what(); }
            }
            ImGui::SameLine();
            if (ImGui::Button("Discard and continue")) { pendingAction_["discard"]=true; actionReady_=true; ImGui::CloseCurrentPopup(); }
            ImGui::SameLine();
            if (ImGui::Button("Cancel")) { pendingAction_=Json::object(); actionRequestId_.clear(); ImGui::CloseCurrentPopup(); }
            ImGui::EndPopup();
        }
    }
#endif

#ifndef LE_BUI
    void DrawAssets() {
            if (BeginPanel("Assets"))
            {
                ImGui::BeginDisabled(Busy());
                ImGui::InputText("Pack URI",assetPackUri_,sizeof(assetPackUri_));
                ImGui::InputTextWithHint("Blender export path","Automatic for one exported checkout",blenderScenePath_,sizeof(blenderScenePath_));
                if(ImGui::Button("Import Blender changes"))
                    try { ImportBlenderScene(Json::object()); }
                    catch(const std::exception& error) { status_=error.what(); }
                ImGui::TextWrapped("Blender import saves this draft and shared geometry, then refreshes the preview. Removed objects are retained; conflicting edits stop the import.");
                if(blenderImportReport_.value("level",std::string())==source_.filename().string()) {
                    ImGui::Text("Last import: %zu meshes, %zu placements, %zu new objects.",
                        blenderImportReport_.at("changed_meshes").size(),blenderImportReport_.at("updated").size(),blenderImportReport_.at("added").size());
                    if(!blenderImportReport_.at("retained_missing").empty()&&ImGui::TreeNode("Removed in Blender; retained in level")) {
                        for(const auto& id:blenderImportReport_.at("retained_missing"))ImGui::TextUnformatted(id.get_ref<const std::string&>().c_str());
                        ImGui::TreePop();
                    }
                }
                if (ImGui::Button("Import asset pack"))
                    try { ImportAssetPack({{"uri",std::string(assetPackUri_)}}); }
                    catch (const std::exception& error) { status_ = error.what(); }
                if (ImGui::BeginCombo("Prefab",selectedPrefab_.empty() ? "Import a pack" : selectedPrefab_.c_str()))
                {
                    for (const auto& prefab : PrefabCatalog())
                    {
                        if (prefab.contains("enemy_type")) continue;
                        const std::string id = prefab.at("id");
                        if (ImGui::Selectable(id.c_str(),selectedPrefab_ == id)) selectedPrefab_ = id;
                    }
                    ImGui::EndCombo();
                }
                ImGui::BeginDisabled(selectedPrefab_.empty());
                ImGui::Checkbox("Highlight new prop",&highlightNewProp_);
                if (ImGui::Button("Place prop"))
                    try { AddProp({{"prefab",selectedPrefab_},{"loot_highlight",highlightNewProp_}}); }
                    catch (const std::exception& error) { status_ = error.what(); }
                ImGui::EndDisabled();
                ImGui::EndDisabled();
                ImGui::TextDisabled("Paths are relative to content/.");
            }
        ImGui::End();
    }
#endif

#ifndef LE_BUI
    void DrawObjects() {
        if(BeginPanel("Objects")) {
            ImGui::SetNextItemWidth(-1);
            ImGui::InputTextWithHint("##search","Search objects",objectFilter_,sizeof(objectFilter_));
            ImGui::TextDisabled("%zu objects | %zu selected",document_["entities"].size(),selection_.size());
            for(const auto& e:document_["entities"]) {
                const std::string id=e["id"],kind=e["kind"];
                if(*objectFilter_&&id.find(objectFilter_)==std::string::npos&&kind.find(objectFilter_)==std::string::npos)continue;
                const auto home=ObjectRegionHome(id);const bool unresolved=!streamDraft_.is_null()&&(home.empty()||home=="MULTIPLE HOMES");
                ImGui::PushStyleColor(ImGuiCol_Text,unresolved?IM_COL32(255,77,51,255):MarkerColor(kind));
                if(ImGui::Selectable((id+(unresolved?"  [HOME REQUIRED]":"")+"##object").c_str(),selection_.empty()?id==selected_:selection_.contains(id))) {
                    ClearStreamBoundsHandle();
                    if(ImGui::GetIO().KeyCtrl&&selection_.contains(id)) {
                        selection_.erase(id);
                        if(selected_==id)selected_=selection_.empty()?"":*selection_.begin();
                    } else {
                        if(!ImGui::GetIO().KeyCtrl)selection_.clear();
                        selection_.insert(id);selected_=id;
                    }
                }
                ImGui::PopStyleColor();
                if(ImGui::IsItemHovered())ImGui::SetTooltip("%s",kind.c_str());
            }
        }
        ImGui::End();
    }
#endif

#ifndef LE_BUI
    void DrawEnemy(std::string id)
    {
        // A local snapshot stays valid when Add waypoint grows the object array.
        Json enemy = *Entity(id);
        const std::string typeId = enemy.value("enemy_type",std::string("watchman"));
        const Json type = EnemyType(typeId);
        if (ImGui::BeginCombo("Enemy type",type.at("label").get<std::string>().c_str()))
        {
            for (const auto& candidate : EnemyTypes())
            {
                const std::string candidateId = candidate.at("id"), label = candidate.at("label");
                if (ImGui::Selectable(label.c_str(),typeId == candidateId))
                    try { SetEntity({{"id",id},{"patch",{{"enemy_type",candidateId}}}}); }
                    catch (const std::exception& error) { status_ = error.what(); }
            }
            ImGui::EndCombo();
        }
        enemy = *Entity(id);
        const std::string behavior = enemy.value("behavior",std::string("patrol"));
        Json route = enemy.value("patrol",Json::array());
        if (ImGui::BeginCombo("Behavior",behavior == "sentry" ? "Sentry (hold / return to post)" : "Patrol (loop route)"))
        {
            for (const char* option : {"sentry","patrol"})
            {
                ImGui::BeginDisabled(std::string(option) == "patrol" && route.size() < 2);
                if (ImGui::Selectable(option,behavior == option))
                    try { SetEntity({{"id",id},{"patch",{{"behavior",option}}}}); }
                    catch (const std::exception& error) { status_ = error.what(); }
                ImGui::EndDisabled();
            }
            ImGui::EndCombo();
        }

        const Json currentType = EnemyType(Entity(id)->value("enemy_type",std::string("watchman")));
        for (const char* key : {"speed","sight_range","hearing_range"})
        {
            const auto* current = Entity(id);
            const bool overridden = current->contains(key), speed = std::string(key) == "speed";
            float value = overridden ? current->at(key).get<float>() : currentType.at(key).get<float>();
            ImGui::PushID(key);
            if (ImGui::DragFloat(key,&value,.02f,speed?.05f:.1f,speed?4.f:128.f,"%.2f",ImGuiSliderFlags_AlwaysClamp))
                try { SetEntity({{"id",id},{"patch",{{key,value}}}}); }
                catch (const std::exception& error) { status_ = error.what(); }
            if (overridden)
            {
                ImGui::SameLine();
                if (ImGui::SmallButton("Use type default"))
                    try { SetEntity({{"id",id},{"patch",{{key,nullptr}}}}); }
                    catch (const std::exception& error) { status_ = error.what(); }
            }
            else { ImGui::SameLine(); ImGui::TextDisabled("type default"); }
            ImGui::PopID();
        }
        const auto visualType=EnemyType(Entity(id)->value("enemy_type",std::string("watchman")));
        if (visualType.contains("visual_prefab"))
        {
            const auto visual=EnemyPrefab(visualType.at("id"));
            ImGui::TextWrapped("Type visual: %s (%s)",visual.at("id").get<std::string>().c_str(),
                UsesTypeVisual(*Entity(id))?"using shared default":"explicit instance visual");
            ImGui::TextWrapped("Resource: %s",DefinitionOrigin(visual.at("id").get<std::string>()).c_str());
        }

        ImGui::Separator();
        ImGui::Text("Patrol route (%zu / 32 points)",route.size());
        for (size_t index = 0; index < route.size(); ++index)
        {
            ImGui::PushID(static_cast<int>(index));
            const std::string pointId = route[index];
            if (ImGui::Selectable((std::to_string(index + 1) + ". " + pointId).c_str())) selected_ = pointId;
            bool changed = false;
            if (index > 0 && ImGui::SmallButton("Up")) { std::swap(route[index],route[index - 1]); changed = true; }
            if (index > 0) ImGui::SameLine();
            if (index + 1 < route.size() && ImGui::SmallButton("Down")) { std::swap(route[index],route[index + 1]); changed = true; }
            if (index + 1 < route.size()) ImGui::SameLine();
            if (ImGui::SmallButton("Remove from route")) { route.erase(route.begin() + index); changed = true; }
            ImGui::PopID();
            if (changed)
            {
                Json patch = {{"patrol",route}};
                if (route.size() < 2) patch["behavior"] = "sentry";
                try
                {
                    SetEntity({{"id",id},{"patch",patch}});
                    if (route.size() < 2) status_ = "Route has fewer than two points; enemy changed to Sentry so the level remains valid.";
                }
                catch (const std::exception& error) { status_ = error.what(); }
                break;
            }
        }
        ImGui::BeginDisabled(route.size() >= 32);
        if (ImGui::BeginCombo("Append existing waypoint","Choose waypoint..."))
        {
            for (const auto& candidate : document_.at("entities"))
                if (candidate.at("kind") == "waypoint")
                {
                    const std::string pointId = candidate.at("id");
                    if (ImGui::Selectable(pointId.c_str()))
                    {
                        route.push_back(pointId);
                        try { SetEntity({{"id",id},{"patch",{{"patrol",route}}}}); }
                        catch (const std::exception& error) { status_ = error.what(); }
                    }
                }
            ImGui::EndCombo();
        }
        if (ImGui::Button("Create + append waypoint"))
        {
            try
            {
                Json position = Entity(id)->at("transform").at("position");
                if (!route.empty()) position = Entity(route.back().get<std::string>())->at("transform").at("position");
                const Json result = AddWaypoint({{"position",position}});
                route.push_back(result.at("entity").at("id"));
                SetEntity({{"id",id},{"patch",{{"patrol",route}}}});
            }
            catch (const std::exception& error) { status_ = error.what(); }
        }
        ImGui::EndDisabled();
        ImGui::TextWrapped("Select a route point above to edit XYZ. Save + Cook adds its viewport marker; use Entity List to select its gizmo. Points are visited in order, then the route loops. Keep each segment clear of walls: navigation currently follows straight segments.");
        ImGui::TextWrapped("Existing waypoints may be shared by several routes. Editing one moves it for all users. Removing a route entry keeps the waypoint object; Delete waypoint refuses points still in use.");
    }
#endif

#ifndef LE_BUI
    void DrawCharacter(const std::string& id)
    {
        if (characterDiagnostics_.contains(id))
        {
            ImGui::SeparatorText("Character animation");
            ImGui::TextWrapped("%s",characterDiagnostics_.at(id).get<std::string>().c_str());
            return;
        }
        const auto found=characters_.find(id);
        if (found==characters_.end()) return;
        auto& instance=found->second;
        const auto& asset=instance.data->asset;

        if (ImGui::Button("Focus guard"))
            try { FocusCharacter(id); } catch (const std::exception& error) { status_=error.what(); }
        ImGui::TextDisabled("N64 cooked keys / shared runtime sampler");
        if (!instance.diagnostic.empty()) ImGui::TextWrapped("%s",instance.diagnostic.c_str());
        const auto chooser=[&](const char* label,int& selected) {
            if (ImGui::BeginCombo(label,selected<0?"Rest pose":asset.clips[selected].id))
            {
                if (ImGui::Selectable("Rest pose",selected<0)) selected=-1;
                for (int i=0;i<asset.clip_count;++i)
                    if (ImGui::Selectable(asset.clips[i].id,selected==i)) selected=i;
                ImGui::EndCombo();
            }
        };
        const int previous=instance.clip;
        chooser("Clip",instance.clip);
        if (previous!=instance.clip) { instance.time=0; instance.playing=false; }
        ImGui::BeginDisabled(instance.clip<0);
        if (ImGui::Button(instance.playing?"Pause animation":"Play animation")) instance.playing=!instance.playing;
        ImGui::SameLine();
        if (ImGui::Button("Reset pose time")) { instance.time=0; instance.playing=false; }
        const float duration=instance.clip<0?1.f:asset.clips[instance.clip].duration;
        if (ImGui::SliderFloat("Time (seconds)",&instance.time,0,duration,"%.3f")) instance.playing=false;
        ImGui::EndDisabled();
        if (ImGui::TreeNode("Blend preview"))
        {
            chooser("Blend toward",instance.blendClip);
            ImGui::SliderFloat("Blend weight",&instance.blend,0,1,"%.2f");
            ImGui::TextWrapped("Both clips sample the displayed time. This tests transitions; gameplay chooses its own clip times and weights.");
            ImGui::TreePop();
        }
        ImGui::BeginDisabled(asset.head_bone<0);
        ImGui::SliderFloat("Attention yaw",&instance.headYaw,-45,45,"%.1f deg");
        ImGui::SliderFloat("Attention pitch",&instance.headPitch,-25,25,"%.1f deg");
        ImGui::EndDisabled();
        if (asset.head_bone<0) ImGui::TextDisabled("This rig has no head attention joint.");
        ImGui::Text("%u bones | %u clips | %.2f KiB key payload",asset.bone_count,asset.clip_count,asset.encoded_bytes/1024.f);
        ImGui::TextWrapped("Preview controls do not change saved gameplay behavior. %s. Lighting remains the desktop preview; Play level checks the N64 result.",
            instance.dynamicMesh?"Connected triangles use exact one-weight deformation":"Rigid joint parts need uniform entity scale");
    }
#endif

#ifndef LE_BUI
    void DrawProperties()
    {
        if (BeginPanel("Inspector"))
        {


            if (auto* entity=Entity(selected_))
            {
                ImGui::TextUnformatted(selected_.c_str());
                ImGui::TextDisabled("Kind: %s",(*entity)["kind"].get<std::string>().c_str());
                ImGui::BeginDisabled(Busy());
                if(streamDraft_.is_object()&&streamDraft_.contains("regions")&&streamDraft_.at("regions").is_array()) {
                    const auto home=ObjectRegionHome(selected_);
                    if(home.empty()||home=="MULTIPLE HOMES")ImGui::TextColored(ImVec4(1,.3f,.2f,1),"Valid home assignment required before cooking");
                    if(ImGui::BeginCombo("Home region",home.empty()?"Unassigned":home.c_str())) {
                        for(const auto& row:streamDraft_.at("regions"))if(StreamRegion(row)) {
                            const auto id=StreamText(row,"id"),object=selected_;
                            if(ImGui::Selectable(id.c_str(),home==id))Defer([this,id,object]{StreamCommand("assign_region",{{"region",id},{"ids",Json::array({object})}});});
                        }
                        ImGui::EndCombo();
                    }
                }
                for (const char* name : {"position","rotation","scale"})
                {
                    const auto& value = (*entity)["transform"][name];
                    float xyz[3] = {value[0],value[1],value[2]};
                    const bool rotation = std::string(name)=="rotation", scale = std::string(name)=="scale";
                    if (ImGui::DragFloat3(name,xyz,rotation?.25f:.02f,scale?.001f:rotation?-3600.f:-1024.f,rotation?3600.f:1024.f,"%.3f"))
                    {
                        try { SetEntity({{"id",selected_},{"patch",{{"transform",{{name,{xyz[0],xyz[1],xyz[2]}}}}}}}); }
                        catch (const std::exception& error) { status_=error.what(); }
                    }
                }
                if (entity->contains("model")) ImGui::TextDisabled("Model: %s",(*entity)["model"].get<std::string>().c_str());
                else if (entity->at("kind")=="static" && entity->contains("collider"))
                    ImGui::TextWrapped("Collision-only proxy. Its position, yaw and scale affect movement and sight/light blocking without adding rendered geometry.");
                if (DeletableProp(*entity))
                {
                    bool highlighted = entity->value("loot_highlight",false);
                    if (ImGui::Checkbox("Loot highlight",&highlighted))
                        try { SetEntity({{"id",selected_},{"patch",{{"loot_highlight",highlighted}}}}); }
                        catch (const std::exception& error) { status_=error.what(); }

                }
                for (const char* name:{"radius","intensity"})
                    if (entity->contains(name))
                    {
                        float value=(*entity)[name];
                        const bool intensity = std::string(name) == "intensity";
                        if (ImGui::DragFloat(name,&value,.02f,0,intensity?16.f:128.f,"%.2f",intensity?ImGuiSliderFlags_AlwaysClamp:0))
                        {
                            try { SetEntity({{"id",selected_},{"patch",{{name,value}}}}); }
                            catch (const std::exception& error) { status_=error.what(); }
                        }
                    }
                if (entity->at("kind") == "light")
                {
                    const Json value = entity->value("color",Json::array({1,.75,.4}));
                    float rgb[3] = {value[0],value[1],value[2]};
                    if (ImGui::ColorEdit3("Light RGB",rgb))
                        try { SetEntity({{"id",selected_},{"patch",{{"color",{rgb[0],rgb[1],rgb[2]}}}}}); }
                        catch (const std::exception& error) { status_=error.what(); }

                }
                if (entity->contains("material")) DrawMaterial(entity->at("material").get<std::string>());

                if (entity->at("kind") == "guard" && ImGui::CollapsingHeader("Behavior",ImGuiTreeNodeFlags_DefaultOpen)) DrawEnemy(selected_);
                DrawInteractions();DrawFloorVertices();
                ImGui::EndDisabled();
            }
        }
        ImGui::End();
    }
#endif

#ifndef LE_BUI
    void DrawEnvironment()
    {

        ImGui::BeginDisabled(Busy());
        bool aa = RenderAA();
        if (ImGui::Checkbox("Hardware antialiasing (ROM)",&aa)) SetRenderSettings({{"hardware_aa",aa}});
        if (!document_.contains("environment"))
        {

            if (ImGui::Button("Add night environment")) SetEnvironment(Json::object());
        }
        else
        {
            DrawProjectorControls();
            const Json environment = document_.at("environment");
            for (const auto& [key,label] : std::vector<std::pair<const char*,const char*>>{
                {"ambient","Shadow fill RGB"},{"moon_color","Moon RGB"},{"fog_color","Distant fog RGB"},
                {"sky_top","Upper sky RGB"},{"sky_bottom","Horizon RGB"}})
            {
                const auto& value = environment.at(key);
                float rgb[3] = {value[0],value[1],value[2]};
                if (ImGui::ColorEdit3(label,rgb))
                    try { SetEnvironment({{key,{rgb[0],rgb[1],rgb[2]}}}); }
                    catch (const std::exception& error) { status_=error.what(); }
            }
            const auto& direction = environment.at("moon_direction");
            float xyz[3] = {direction[0],direction[1],direction[2]};
            if (ImGui::DragFloat3("Direction toward moon",xyz,.01f,-1,1,"%.2f",ImGuiSliderFlags_AlwaysClamp))
                try { SetEnvironment({{"moon_direction",{xyz[0],xyz[1],xyz[2]}}}); }
                catch (const std::exception& error) { status_=error.what(); }
            for (const auto& [key,label] : std::vector<std::pair<const char*,const char*>>{
                {"moon_intensity","Moon intensity"},{"exposure","Exposure"},
                {"fog_near","Fog starts (m)"},{"fog_far","Fog full (m)"}})
            {
                float value = environment.at(key);
                const std::string field = key;
                const float minimum = field == "exposure" ? .05f : 0;
                const float maximum = field == "moon_intensity" ? 16 : field == "exposure" ? 8 : 1024;
                if (ImGui::DragFloat(label,&value,.02f,minimum,maximum,"%.2f",ImGuiSliderFlags_AlwaysClamp))
                    try { SetEnvironment({{key,value}}); }
                    catch (const std::exception& error) { status_=error.what(); }
            }
            ImGui::TextWrapped("Keep shadow fill low and shape visibility with moonlit faces and warm lamps. Roofs and walls block both moonlight and point lights in the game. Exposure brightens the image without changing guard perception.");
            ImGui::TextWrapped("Save + Cook updates the desktop preview. Build + Play is the reference for N64 lighting, fog and contrast.");
        }
        ImGui::EndDisabled();
    }
#endif

#ifndef LE_BUI
    void DrawMaterial(const std::string& id)
    {
        if (!ImGui::CollapsingHeader("Material")) return;
        const Json definitions=ResolvedDefinitions("materials");
        const auto found=std::find_if(definitions.begin(),definitions.end(),[&](const Json& item) { return item.at("id")==id; });
        const Json* material=found==definitions.end()?nullptr:&*found;
        if (!material) return;
        const std::string origin=DefinitionOrigin(id);
        ImGui::TextWrapped("%s (%s)",id.c_str(),origin.empty()?"level material":"linked shared material");
        const bool hasUVs = HasMaterialUVs(*Entity(selected_));
        if (!hasUVs) ImGui::TextWrapped("Mesh has no complete UVs. Showing untextured materials.");
        if (ImGui::BeginCombo("Use material",id.c_str()))
        {
            for (const auto& entry : definitions)
            {
                if (!hasUVs && entry.contains("texture")) continue;
                const std::string key = entry.at("id");
                if (ImGui::Selectable(key.c_str(),key==id))
                    try { SetEntity({{"id",selected_},{"patch",{{"material",key}}}}); }
                    catch (const std::exception& error) { status_=error.what(); }
            }
            ImGui::EndCombo();
        }
        if (ImGui::Button("Make unique for this object"))
        {
            try { MakeMaterialUnique({{"id",selected_}}); }
            catch (const std::exception& error) { status_=error.what(); }
            return;
        }
        if (!origin.empty()) ImGui::TextWrapped("Source: %s. Edit this resource, then Save + Cook or reopen the level to refresh. The level retains its link.",origin.c_str());
        ImGui::BeginDisabled(!origin.empty());
        bool both=material->value("double_sided",true);
        if (ImGui::Checkbox("Draw both sides (ROM)",&both)) SetMaterial({{"id",id},{"patch",{{"double_sided",both}}}});
        const std::string finish = material->value("finish","matte");
        if (ImGui::BeginCombo("Finish",finish.c_str()))
        {
            for (const char* option : {"matte","brass","steel"})
                if (ImGui::Selectable(option,finish==option))
                    SetMaterial({{"id",id},{"patch",{{"finish",option}}}});
            ImGui::EndCombo();
        }
        if (finish!="matte")
        {
            float polish = material->value("polish",.8f);
            if (ImGui::SliderFloat("Polish",&polish,0,1,"%.2f",ImGuiSliderFlags_AlwaysClamp))
                SetMaterial({{"id",id},{"patch",{{"polish",polish}}}});
            ImGui::TextWrapped("Use a light tint. Check moving highlights in Build > Run level in Ares.");
        }
        const auto& color = material->at("color");
        float rgba[4] = {color[0],color[1],color[2],color[3]};
        if (ImGui::ColorEdit4("Surface RGBA",rgba))
            try { SetMaterial({{"id",id},{"patch",{{"color",{rgba[0],rgba[1],rgba[2],rgba[3]}}}}}); }
            catch (const std::exception& error) { status_=error.what(); }
        const Json emission = material->value("emissive",Json::array({0,0,0}));
        float rgb[3] = {emission[0],emission[1],emission[2]};
        if (ImGui::ColorEdit3("Emission RGB",rgb))
            try { SetMaterial({{"id",id},{"patch",{{"emissive",{rgb[0],rgb[1],rgb[2]}}}}}); }
            catch (const std::exception& error) { status_=error.what(); }

        if (material->contains("texture"))
        {
            Json texture = material->at("texture");
            bool detail = material->value("detail",false);
            if (ImGui::Checkbox("Stream extra detail (ROM)",&detail))
                SetMaterial({{"id",id},{"patch",{{"detail",detail}}}});
            if (detail) ImGui::TextWrapped("%s",TextureDetailHint(*material).c_str());
            ImGui::TextWrapped("Texture: %s",texture.at("uri").get<std::string>().c_str());
            if (ImGui::BeginCombo("Pixel format",texture.value("format","RGBA16").c_str()))
            {
                for (const char* option : {"RGBA16","CI4","CI8"})
                    if (ImGui::Selectable(option,texture.value("format","RGBA16")==option))
                    {
                        texture["format"]=option;
                        if (texture["format"]=="RGBA16") texture.erase("palette");
                        try { SetMaterial({{"id",id},{"patch",{{"texture",texture}}}}); }
                        catch (const std::exception& error) { status_=error.what(); }
                    }
                ImGui::EndCombo();
            }
            for (const auto& [key,label] : std::vector<std::pair<const char*,const char*>>{{"width","Cooked width"},{"height","Cooked height"}})
            {
                int size = texture.at(key);
                if (ImGui::BeginCombo(label,std::to_string(size).c_str()))
                {
                    for (int option : {8,16,32,64})
                        if (ImGui::Selectable(std::to_string(option).c_str(),size==option))
                        {
                            texture[key]=option;
                            try { SetMaterial({{"id",id},{"patch",{{"texture",texture}}}}); }
                            catch (const std::exception& error) { status_=error.what(); }
                        }
                    ImGui::EndCombo();
                }
            }
            const auto memory=TextureFootprint(material->at("texture"));
            ImGui::Text("Resident pixels + palette: %d bytes",memory.pixels+memory.palette);
            ImGui::Text("TMEM pixels: %d / %d bytes",memory.tile,memory.tileLimit);
            if (memory.palette) ImGui::TextWrapped("%d-byte palette; indexed textures use the upper 2 KiB of TMEM for palette lookup.",memory.palette);
            if (material->at("texture").contains("palette"))
                ImGui::Text("Authored palette: %d colors (edit source resource)",static_cast<int>(material->at("texture").at("palette").size()));
        }
        ImGui::EndDisabled();
    }
#endif

    void RefreshStreamCookReport()
    {
        streamCookReport_=Json::object();streamCookReportPath_.clear();savedRomDiagnostics_=Json::object();savedRomBindings_=Json::object();diagnosticsChecked_={};
        std::vector<std::pair<fs::file_time_type,fs::path>> candidates;
        std::error_code error;const auto build=root_/"build";
        if(!fs::is_directory(build,error))return;
        const auto add=[&](const fs::path& work){if(fs::is_regular_file(work/"build.json",error))candidates.emplace_back(fs::last_write_time(work/"build.json",error),work);};
        add(build);
        for(const auto& entry:fs::recursive_directory_iterator(build,fs::directory_options::skip_permission_denied,error))
            if(entry.is_regular_file(error)&&entry.path().filename()=="build.json")add(entry.path().parent_path());
        std::sort(candidates.begin(),candidates.end(),[](const auto& a,const auto& b){return a.first>b.first;});
        for(const auto& [modified,work]:candidates)try{
            const auto manifest=ReadJson(work/"build.json"),debug=ReadJson(work/"runtime_debug_map.json");
            if(debug.at("build_id")!=manifest.at("signature")||debug.at("rom_sha256")!=manifest.at("rom_sha256")||
               DlStreamPlay::FileSha256((work/"runtime_debug_map.json").string())!=manifest.at("runtime_debug_map_sha256").get<std::string>())continue;
            const auto rom=root_/manifest.at("rom").get<std::string>();
            if(DlStreamPlay::FileSha256(rom.string())!=manifest.at("rom_sha256").get<std::string>())continue;
            for(const auto& entry:manifest.at("level_catalog").at("levels")){
                if(fs::path(entry.at("source").get<std::string>()).lexically_normal()!=source_.lexically_normal())continue;
                const auto& content=entry.at("content");const bool mission=content.value("experimental_stream",false);
                if(mission!=!streamPath_.empty())continue;
                if(mission&&(fs::path(entry.at("mission_manifest").get<std::string>()).lexically_normal()!=streamPath_.lexically_normal()||content.at("mission_manifest_sha256")!=streamSavedSha_))continue;
                for(const auto& mapped:debug.at("levels")){
                    if(mapped.at("id")!=entry.at("id")||mapped.at("source")!=entry.at("source")||!mapped.contains("renderer_diagnostics"))continue;
                    const auto& policy=mapped.at("renderer_diagnostics");const auto& identity=policy.at("identity");
                    if(identity.at("build_id")!=manifest.at("signature")||identity.at("rom_sha256")!=manifest.at("rom_sha256")||identity.at("source_file_sha256")!=sourceSavedSha_)continue;
                    if(mission&&(mapped.at("mission_manifest")!=entry.at("mission_manifest")||identity.at("package_sha256")!=content.at("mission").at("report").at("package_sha256")))continue;
                    streamCookReport_=content;streamCookReportPath_=work/"build.json";
                    savedRomDiagnostics_={{"identity",identity},{"renderer_diagnostics",policy},{"render_options",mapped.value("render_options",Json::object())},
                        {"runtime_debug_map",(work/"runtime_debug_map.json").string()},{"rom",rom.string()}};
                    savedRomBindings_={{"source_file_sha256",identity.at("source_file_sha256")},{"mission",mission},
                        {"dependencies",mission?content.at("mission").at("report").at("content_dependencies"):content.at("dependencies")},
                        {"debug_sha256",manifest.at("runtime_debug_map_sha256")}};
                    if(mission)savedRomBindings_["mission_manifest_sha256"]=content.at("mission_manifest_sha256");return;
                }
            }
        }catch(const std::exception&){}
    }
#ifndef LE_BUI
    void DrawBuild()
    {
        if (BeginPanel("Build & Diagnostics"))
        {
            ImGui::BeginDisabled(Busy());
            if (ImGui::Button("Save + Cook")) Save(false);
            ImGui::SameLine(); if (ImGui::Button("Play level")) Save(true,{},"level");
            ImGui::SameLine(); if (ImGui::Button("Play game menu")) Save(true,{},"menu");
            std::string startLabel="Default spawn";
            for (const auto& start : document_.value("test_starts",Json::array()))
                if (start.at("id")==testStart_) startLabel=start.value("label",testStart_);
            if (ImGui::BeginCombo("Test start",startLabel.c_str()))
            {
                if (ImGui::Selectable("Default spawn",testStart_=="default")) testStart_="default";
                for (const auto& start : document_.value("test_starts",Json::array()))
                {
                    const std::string id=start.at("id");
                    if (ImGui::Selectable(start.value("label",id).c_str(),testStart_==id)) testStart_=id;
                }
                ImGui::EndCombo();
            }
            if (ImGui::Button("Build ROM only")) Save(true);
            ImGui::EndDisabled();
            ImGui::SameLine(); if (ImGui::Button("Reset Layout")) ResetWorkspace();
            ImGui::SameLine(); ImGui::TextUnformatted(Busy()?"Working...":dirty_?"Unsaved changes":"Saved");
            ImGui::TextWrapped("%s",status_.c_str());
            ImGui::TextWrapped("Level: %s",source_.filename().string().c_str());
            if (!report_.empty())
            {
                const Json counts = report_.value("counts",Json::object());
                ImGui::Text("Measured cook %.2f ms | source models %d | triangles %d",report_.value("elapsed_ms",0.0),counts.value("models",0),counts.value("instanced_triangles",0));
            }
            DrawRenderDiagnostics();
            if (ImGui::CollapsingHeader("Last compiler log")) ImGui::TextUnformatted(Tail(queue_/"compiler.log").c_str());
            if (ImGui::CollapsingHeader("Last ROM build log")) ImGui::TextUnformatted(Tail(queue_/"rom-build.log").c_str());
        }
        ImGui::End();
    }
#endif

#ifndef LE_BUI
    static void AudioInteger(Json& object, const char* key, const char* label)
    {
        int value = object.value(key,0);
        if (ImGui::InputInt(label,&value)) object[key] = value;
    }
#endif

#ifndef LE_BUI
    static void AudioKiB(Json& object, const char* key, const char* label)
    {
        float value = object.contains(key) && object[key].is_number() ? object[key].get<float>()/1024.f : 0;
        if (ImGui::DragFloat(label,&value,.25f,0,8192,"%.2f KiB",ImGuiSliderFlags_AlwaysClamp))
            object[key] = static_cast<int64_t>(std::llround(value*1024.0));
    }
#endif

#ifndef LE_BUI
    void DrawAudio()
    {
        if (BeginPanel("Audio Memory"))
        {
            ImGui::TextColored(ImVec4(1,.76f,.3f,1),"PLANNING ONLY - no runtime measurements");
            ImGui::TextWrapped("The 256 KiB starting envelope is illustrative, not an approved project allocation. RAM totals include retained pools, overlap and explicit allowances. ROM storage is separate.");
            if (audioReport_.contains("scenarios"))
            {
                const auto& scenarios = audioReport_["scenarios"];
                std::string label = audioScenario_;
                for (const auto& item : scenarios) if (item.at("id")==audioScenario_) label=item.value("label",audioScenario_);
                if (ImGui::BeginCombo("Scenario",label.c_str()))
                {
                    for (const auto& item : scenarios)
                    {
                        const std::string id=item.at("id"), text=item.value("label",id);
                        if (ImGui::Selectable((text+"##"+id).c_str(),id==audioScenario_)) audioScenario_=id;
                    }
                    ImGui::EndCombo();
                }
                for (const auto& item : scenarios) if (item.at("id")==audioScenario_)
                {
                    const double total=item.value("total_ram_bytes",0.0);
                    const double budget=item.contains("budget_bytes") && item["budget_bytes"].is_number()?item["budget_bytes"].get<double>():0;
                    ImGui::Text("RAM estimate %.2f KiB | envelope %.2f KiB",total/1024,budget/1024);
                    if (budget>0) ImGui::Text("Allowance remaining: %.2f KiB",(budget-total)/1024);
                    else ImGui::TextUnformatted("No RAM envelope assigned");
                    ImGui::ProgressBar(static_cast<float>(budget>0?std::clamp(total/budget,0.0,1.0):0),ImVec2(-1,0),"Costs and allowances / illustrative envelope");
                    ImGui::Text("Mixer channels in scenario: %d",item.value("mixer_channels",0));
                    const std::string state=item.value("conditional_budget_state",item.value("budget_status",std::string("unverified")));
                    ImGui::TextWrapped("Estimate state: %s. Positive headroom is not proof that runtime fits.",state.c_str());
                    if (ImGui::BeginTable("Audio breakdown",2,ImGuiTableFlags_RowBg|ImGuiTableFlags_BordersInnerH))
                    {
                        ImGui::TableSetupColumn("RAM component"); ImGui::TableSetupColumn("KiB"); ImGui::TableHeadersRow();
                        for (const auto& [name,value] : item.at("components").items())
                        {
                            ImGui::TableNextRow(); ImGui::TableNextColumn();
                            std::string text=name; std::replace(text.begin(),text.end(),'_',' ');
                            ImGui::TextUnformatted(text.c_str()); ImGui::TableNextColumn(); ImGui::Text("%.2f",value.get<double>()/1024);
                        }
                        ImGui::EndTable();
                    }
                    const auto coverage=item.value("coverage",Json::object());
                    if (coverage.contains("unmeasured_items"))
                    {
                        ImGui::TextColored(ImVec4(1,.76f,.3f,1),"Unmeasured / unknown costs");
                        for (const auto& unknown : coverage["unmeasured_items"])
                        {
                            const auto text=unknown.is_string()?unknown.get<std::string>():unknown.dump();
                            ImGui::TextWrapped("- %s",text.c_str());
                        }
                    }
                }
                const auto summary=audioReport_.value("summary",Json::object());
                ImGui::Separator();
                ImGui::Text("ROM payload %.2f KiB | container overhead %.2f KiB",summary.value("rom_encoded_payload_bytes",0.0)/1024,summary.value("rom_container_overhead_bytes",0.0)/1024);
                ImGui::Text("Peak RAM estimate %.2f KiB (%s)",summary.value("peak_ram_bytes",0.0)/1024,summary.value("peak_scenario_id",std::string()).c_str());
            }
            else ImGui::TextWrapped("No audio estimate available. Build the editor or recalculate a saved planning manifest.");
            if (!audioDraft_.empty() && ImGui::CollapsingHeader("Adjust planning assumptions"))
            {
                ImGui::BeginDisabled(Busy());
                AudioInteger(audioDraft_["output"],"sample_rate_hz","Output rate (Hz)");
                AudioInteger(audioDraft_["output"],"buffer_frames","Stereo frames per buffer");
                AudioInteger(audioDraft_["output"],"buffer_count","Output buffer count");
                const double rate = audioDraft_["output"].value("sample_rate_hz",0.0);
                const double frames = audioDraft_["output"].value("buffer_frames",0.0);
                const double count = audioDraft_["output"].value("buffer_count",0.0);
                if (rate > 0) ImGui::Text("Buffer duration %.2f ms | allocated capacity %.2f ms",1000*frames/rate,1000*frames*count/rate);
                ImGui::TextWrapped("With fixed frames, changing output Hz changes duration, not bytes. Base payload is frames x 4 x count; the report adds padding/alignment. Actual queued latency must be measured.");
                bool assignBudget = !audioDraft_["budget"].is_null();
                if (ImGui::Checkbox("Assign an illustrative RAM envelope",&assignBudget))
                    audioDraft_["budget"] = assignBudget ? Json{{"ram_bytes",262144},{"status","illustrative"},{"note","Editable planning envelope; not an approved project allocation."}} : Json(nullptr);
                ImGui::BeginDisabled(!assignBudget);
                AudioKiB(audioDraft_["budget"],"ram_bytes","Illustrative RAM envelope");
                ImGui::EndDisabled();
                AudioKiB(audioDraft_["buffer_pool"],"decoded_bytes","Retained decoded pool");
                AudioKiB(audioDraft_["buffer_pool"],"decoder_workspace_bytes","Retained decoder workspace");
                AudioInteger(audioDraft_["buffer_pool"],"channel_capacity","Provisioned mixer channels");
                AudioKiB(audioDraft_["allowances"],"runtime_bytes","Runtime metadata allowance");
                AudioKiB(audioDraft_["allowances"],"allocator_bytes","Allocator allowance");
                AudioKiB(audioDraft_["allowances"],"unmeasured_bytes","Unmeasured-cost allowance");
                AudioKiB(audioDraft_["allowances"],"reserve_bytes","Reserve");
                ImGui::TextWrapped("Output rate does not automatically resize authored voice windows. Pools are explicit provisioning assumptions. Apply saves this planning manifest; it does not allocate game memory.");
                if (ImGui::Button("Apply + Recalculate"))
                    try { RecalculateAudio(audioDraft_,true); } catch (const std::exception& error) { audioStatus_=error.what(); }
                ImGui::SameLine();
                if (ImGui::Button("Discard draft")) audioDraft_=audioConfig_;
                ImGui::EndDisabled();
                if (audioDraft_!=audioConfig_) ImGui::TextUnformatted("Unapplied planning changes");
            }
            ImGui::BeginDisabled(Busy() || audioDraft_ != audioConfig_);
            if (ImGui::Button("Recalculate saved plan"))
                try { RecalculateAudio(ReadJson(root_/"content/audio_budget.json"),false); } catch (const std::exception& error) { audioStatus_=error.what(); }
            ImGui::EndDisabled();
            ImGui::TextWrapped("%s",audioStatus_.c_str());
        }
        ImGui::End();
    }
#endif

#ifndef LE_BUI
    void Draw()
    {
        if(panels_.at("Play Inspector"))DrawNative();
        ImGui::BeginDisabled(engine_.IsPlaying());
        DrawLevels();
        ImGui::BeginDisabled(!pendingAction_.empty());
        if(!engine_.IsPlaying()) {
            if(panels_.at("Objects"))DrawObjects();
            if(panels_.at("Inspector"))DrawProperties();
        }
        if(panels_.at("Blockout & Groups"))DrawAuthoring();
        if(panels_.at("Assets"))DrawAssets();
        if(panels_.at("Environment")){if(BeginPanel("Environment"))DrawEnvironment();ImGui::End();}
        if(panels_.at("Animation")){if(BeginPanel("Animation")){if(characters_.contains(selected_))DrawCharacter(selected_);else ImGui::TextDisabled("Select a character.");}ImGui::End();}
        if(panels_.at("Build & Diagnostics"))DrawBuild();
        if(panels_.at("Audio Memory"))DrawAudio();
        ImGui::EndDisabled();ImGui::EndDisabled();
        if(panels_.at("Controls")) {
            if(BeginPanel("Controls")) {
                ImGui::SeparatorText("Editing");
                ImGui::TextUnformatted("Ctrl+S  Save + Cook\nCtrl+Z / Ctrl+Y  Undo / Redo\nCtrl+click  Select multiple objects\nWindow  Open tools and diagnostics");
                ImGui::SeparatorText("Play");
                ImGui::TextUnformatted("WASD  Move\nMouse / arrows  Look\nZ  Crouch     Space  Jump\nE  Interact   N  Noise\nR  Restart    Escape  Pause / release mouse");
            }
            ImGui::End();
        }
        FinishWorkspace();
        // Startup warm-up frames can precede custom panel creation. Select our
        // authoring tabs once they exist, only after a default/reset layout.
        if (focusProjectTabs)
        {
            for (const char* name : {"Objects","Inspector"})
                if (auto* window = ImGui::FindWindowByName(name); window && window->DockNode)
                {
                    window->DockNode->SelectedTabId = window->TabId;
                    if (auto* tabs = window->DockNode->TabBar)
                        tabs->SelectedTabId = tabs->NextSelectedTabId = window->TabId;
                }
            focusProjectTabs = false;
            ImGui::MarkIniSettingsDirty();
        }
    }
#endif

};
} // namespace

int main(int argc, char** argv)
{
    try
    {
        fs::path root=argc>1?fs::absolute(argv[1]):fs::current_path();
        while (!fs::exists(root/"tools/compile_level.py"))
        {
            if (root==root.parent_path()) throw std::runtime_error("Pass the DarkLantern64 repository directory as the first argument");
            root=root.parent_path();
        }
        fs::current_path(root);
        const fs::path source = argc>2 ? fs::absolute(argv[2]) : root/"content/first_room.json";
        DemoEditor editor(root,source,argc>2);
        editor.Initialize();
        editor.Loop();
        return 0;
    }
    catch (const std::exception& error)
    {
        std::cerr << "Editor failed: " << error.what() << std::endl;
        MessageBoxA(nullptr,error.what(),"DarkLantern64 editor",MB_OK|MB_ICONERROR);
        return 1;
    }
}
