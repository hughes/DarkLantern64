#pragma once

#include <BUI_kit.h>
#include <array>
#include <editor/native/AreaWorkspace.h>
#include <map>
#include <nlohmann/json.hpp>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>

namespace dl64
{
// The kit owns geometry; the project owns the editor displayed in each area.
// Map project editors onto the engine's viewport/non-viewport area identities so
// its existing AreaTree can enforce split/join and render-channel capacity.
class NativePanelWorkspace
{
  public:
    using Nodes = lightengine::native::AreaNodeMap;
    using EngineAreas = lightengine::native::EditorAreas;
    using Kind = lightengine::native::EditorKind;
    inline static constexpr std::array<const char*, 15> PanelNames{"Viewport",
                                                                   "Objects",
                                                                   "Inspector",
                                                                   "Levels",
                                                                   "Blockout & Groups",
                                                                   "Assets",
                                                                   "Environment",
                                                                   "Animation",
                                                                   "Streaming",
                                                                   "Play Inspector",
                                                                   "Build & Diagnostics",
                                                                   "Project Status",
                                                                   "Audio Memory",
                                                                   "Renderer resources",
                                                                   "Controls"};

    EngineAreas areas;

    static bool KnownPanel(std::string_view panel)
    {
        for (const auto* name : PanelNames)
            if (panel == name)
                return true;
        return false;
    }
    static NativePanelWorkspace Defaults()
    {
        NativePanelWorkspace result;
        std::string error;
        if (!result.Add("objects", "Objects", error) || !result.Add("viewport", "Viewport", error, 0) ||
            !result.Add("inspector", "Inspector", error))
            throw std::logic_error(error);
        return result;
    }
    std::string Panel(std::string_view id) const
    {
        const auto found = panels_.find(std::string(id));
        return found == panels_.end() ? std::string() : found->second;
    }
    bool Add(std::string id, std::string panel, std::string& error, std::optional<uint32_t> viewport = {})
    {
        error.clear();
        if (!KnownPanel(panel))
        {
            error = "Unknown project panel";
            return false;
        }
        if (!areas.Add(id, panel == "Viewport" ? Kind::Viewport : Kind::Effects, error, {}, viewport))
            return false;
        panels_[std::move(id)] = std::move(panel);
        return true;
    }
    bool SetPanel(std::string_view id, std::string panel, std::string& error)
    {
        error.clear();
        if (!KnownPanel(panel))
        {
            error = "Unknown project panel";
            return false;
        }
        if (!areas.SetEditor(id, panel == "Viewport" ? Kind::Viewport : Kind::Effects, error))
            return false;
        panels_[std::string(id)] = std::move(panel);
        return true;
    }
    // AreaTree has already added the new engine identity before this callback.
    // A join may have retired its source, which remains available until Settle.
    bool ClonePanel(const std::string& id, const std::string& source, std::string& error)
    {
        error.clear();
        auto panel = Panel(source);
        if (panel.empty())
            if (const auto retired = retired_.find(source); retired != retired_.end())
                panel = retired->second;
        const auto* area = areas.Find(id);
        if (panel.empty() || !area || (area->editor == Kind::Viewport) != (panel == "Viewport"))
        {
            error = "A split project panel requires a matching source editor";
            return false;
        }
        panels_[id] = std::move(panel);
        return true;
    }
    void RetirePanel(const std::string& id)
    {
        if (auto found = panels_.find(id); found != panels_.end())
        {
            retired_[id] = found->second;
            panels_.erase(found);
        }
    }
    void Settle()
    {
        for (auto found = panels_.begin(); found != panels_.end();)
            if (!areas.Find(found->first))
                found = panels_.erase(found);
            else
                ++found;
        retired_.clear();
    }
    bool HasGraph() const
    {
        return graph_.has_value();
    }
    bool Capture(BKNode* screen, const Nodes& nodes, std::string& error)
    {
        lightengine::native::AreaWorkspace candidate;
        if (!ValidatePanels(areas, panels_, error) ||
            !lightengine::native::CaptureAreaWorkspace(areas, screen, nodes, candidate, error))
            return false;
        graph_ = std::move(candidate);
        return true;
    }
    bool RestoreScreen(BKNode* screen, Nodes& nodes, std::string& error) const
    {
        if (!graph_)
        {
            error = "The project workspace has no captured area graph";
            return false;
        }
        auto graph = *graph_;
        graph.areas = areas;
        if (!ValidatePanels(areas, panels_, error) ||
            !lightengine::native::RestoreAreaWorkspaceScreen(screen, graph, nodes, error))
            return false;
        for (const auto& [id, node] : nodes)
            BK_set_str(node, "editor", Panel(id).c_str());
        return true;
    }
    std::string Serialize() const
    {
        if (!graph_)
            throw std::logic_error("Capture the project area graph before serializing it");
        std::string error;
        if (!ValidatePanels(areas, panels_, error))
            throw std::logic_error(error);
        auto graph = *graph_;
        graph.areas = areas;
        // The engine's generic non-viewport kind is an implementation detail;
        // saved kit labels must follow the project's current assignments too.
        auto layout = nlohmann::json::parse(graph.layout);
        for (size_t index = 0; index < graph.nodeIds.size(); ++index)
        {
            layout["areas"][index]["editor"] = Panel(graph.nodeIds[index]);
            // Live kit serials change on rebuild. Project identity comes from
            // nodeIds; canonicalize incidental numeric IDs for stable saves.
            layout["areas"][index]["id"] = index + 1;
        }
        graph.layout = layout.dump();
        auto state = nlohmann::json::parse(lightengine::native::SerializeAreaWorkspace(graph));
        state["projectPanels"] = panels_;
        auto text = state.dump();
        if (text.size() > lightengine::native::AreaWorkspace::MaxSerializedBytes)
            throw std::logic_error("The complete project workspace exceeds 1 MiB");
        return text;
    }
    // Parsing and geometry validation complete before replacing any good state.
    bool Restore(std::string_view text, std::string& error)
    {
        error.clear();
        if (text.empty() || text.size() > lightengine::native::AreaWorkspace::MaxSerializedBytes ||
            text.find('\0') != std::string_view::npos)
        {
            error = "Project workspace JSON requires 1..1048576 bytes without NULs";
            return false;
        }
        try
        {
            bool deep = false;
            const auto state = nlohmann::json::parse(text.begin(), text.end(),
                                                     [&deep](int depth, nlohmann::json::parse_event_t, nlohmann::json&)
                                                     {
                                                         deep |= depth > 64;
                                                         return !deep;
                                                     });
            if (deep || !state.is_object() || !state.contains("projectPanels") || !state["projectPanels"].is_object() ||
                state["projectPanels"].size() > EngineAreas::MaxAreas)
            {
                error = "Project workspace requires a bounded projectPanels object";
                return false;
            }
            NativePanelWorkspace candidate;
            lightengine::native::AreaWorkspace graph;
            if (!lightengine::native::ParseAreaWorkspace(text, graph, error))
                return false;
            if (graph.legacy)
            {
                error = "Project panel workspaces require complete version-3 geometry";
                return false;
            }
            candidate.areas = graph.areas;
            for (const auto& [id, panel] : state["projectPanels"].items())
            {
                if (!panel.is_string())
                {
                    error = "Project panel assignments must be strings";
                    return false;
                }
                candidate.panels_[id] = panel.get<std::string>();
            }
            if (!ValidatePanels(candidate.areas, candidate.panels_, error))
                return false;
            candidate.graph_ = std::move(graph);
            *this = std::move(candidate);
            return true;
        }
        catch (const nlohmann::json::exception& exception)
        {
            error = std::string("Cannot read project panel workspace: ") + exception.what();
            return false;
        }
    }

  private:
    static bool ValidatePanels(const EngineAreas& areas, const std::map<std::string, std::string>& panels,
                               std::string& error)
    {
        error.clear();
        if (areas.Areas().empty() || panels.size() != areas.Areas().size())
        {
            error = "Every project area requires exactly one panel assignment";
            return false;
        }
        for (const auto& area : areas.Areas())
        {
            const auto found = panels.find(area.id);
            if (found == panels.end() || !KnownPanel(found->second) ||
                area.editor != (found->second == "Viewport" ? Kind::Viewport : Kind::Effects))
            {
                error = "Project panel assignments must match their viewport identities";
                return false;
            }
        }
        return true;
    }
    std::map<std::string, std::string> panels_, retired_;
    std::optional<lightengine::native::AreaWorkspace> graph_;
};
} // namespace dl64
