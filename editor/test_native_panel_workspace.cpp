#include "native_panel_workspace.h"

#include <BUI_kit.h>
#include <GPU_raster.h>
#include <editor/native/AreaTree.h>
#include <iostream>
#include <memory>
#include <set>
#include <vector>

#define CHECK(value)                                                                                                   \
    do                                                                                                                 \
    {                                                                                                                  \
        if (!(value))                                                                                                  \
            throw std::runtime_error(std::to_string(__LINE__) + ": " + #value);                                        \
    } while (0)

namespace
{
using Workspace = dl64::NativePanelWorkspace;
using Json = nlohmann::json;
constexpr int Width = 1200, Height = 800;

struct Host
{
    Workspace workspace;
    Workspace::Nodes nodes;
    BKNode* screen = BK_node_new("screen");
    BKContext* context = BK_context_new(screen);
    BuiRaster* raster = BUI_raster_create(Width, Height);
    std::unique_ptr<lightengine::native::AreaTree> tree;
    std::vector<std::string> errors;
    bool loading = false;
    int made = 0, closed = 0;

    Host()
    {
        CHECK(screen && context && raster);
        BK_set_animations(0);
        lightengine::native::AreaTree::Callbacks callbacks;
        callbacks.clone = [this](const std::string& id, const std::string& source)
        {
            std::string error;
            if (!workspace.ClonePanel(id, source, error))
                errors.push_back(error);
        };
        callbacks.close = [this](const std::string& id)
        {
            workspace.RetirePanel(id);
            ++closed;
        };
        callbacks.build = [this](const auto& state, BKNode* node)
        {
            BK_set_str(node, "editor", workspace.Panel(state.id).c_str());
            ++made;
        };
        callbacks.changed = [this] { workspace.Settle(); };
        callbacks.error = [this](const std::string& error) { errors.push_back(error); };
        tree = std::make_unique<lightengine::native::AreaTree>(workspace.areas, nodes, std::move(callbacks));
        BKHost host{};
        host.data = this;
        host.emit = [](void* data, BKNode* node, int kind, void*, double a, double b)
        {
            auto& self = *static_cast<Host*>(data);
            if (!self.loading)
                try
                {
                    self.tree->HandleEvent(node, kind, a, b);
                }
                catch (const std::exception& error)
                {
                    self.errors.push_back(error.what());
                }
        };
        BK_context_set_host(context, &host);
    }
    ~Host()
    {
        loading = true;
        tree.reset();
        BK_context_free(context);
        BK_node_free(screen);
        BUI_raster_free(raster);
    }
    BKNode* Single(const std::string& panel = "Assets")
    {
        std::string error;
        CHECK(workspace.Add("project/only", panel, error));
        auto* area = BK_node_new("area");
        CHECK(area && BK_node_add(screen, area, -1));
        nodes["project/only"] = area;
        tree->Attach(screen);
        Render();
        return area;
    }
    void Render()
    {
        BK_render(context, raster, Width, Height, 1);
        CHECK(errors.empty());
    }
    std::string Save()
    {
        std::string error;
        CHECK(workspace.Capture(screen, nodes, error));
        return workspace.Serialize();
    }
    void Restore(const std::string& text)
    {
        CHECK(BK_node_child_count(screen) == 0);
        std::string error;
        CHECK(workspace.Restore(text, error));
        loading = true;
        CHECK(workspace.RestoreScreen(screen, nodes, error));
        loading = false;
        tree->Attach(screen);
        Render();
    }
    void Drag(int x0, int y0, int x1, int y1)
    {
        BK_motion(context, x0, y0, 0);
        CHECK(BK_press(context, x0, y0, BK_BUTTON1));
        BK_motion(context, (x0 + x1) / 2, (y0 + y1) / 2, BK_BUTTON1);
        BK_motion(context, x1, y1, BK_BUTTON1);
        BK_release(context, x1, y1, 0);
        Render();
    }
};

void DefaultsAndSelections()
{
    auto workspace = Workspace::Defaults();
    CHECK(workspace.areas.Areas().size() == 3);
    CHECK(workspace.Panel("objects") == "Objects" && workspace.Panel("viewport") == "Viewport");
    CHECK(workspace.Panel("inspector") == "Inspector" && workspace.Panel("absent").empty());
    CHECK(!workspace.HasGraph());
    std::set<std::string> names;
    std::string error;
    for (const auto* name : Workspace::PanelNames)
    {
        CHECK(names.insert(name).second && Workspace::KnownPanel(name));
        CHECK(workspace.SetPanel("objects", name, error));
        CHECK(workspace.Panel("objects") == name);
        CHECK(workspace.Panel("viewport") == "Viewport" && workspace.Panel("inspector") == "Inspector");
        if (std::string_view(name) == "Viewport")
            CHECK(workspace.areas.Find("objects")->viewportId == 1);
    }
    CHECK(names.size() == 15);
    const auto before = workspace.areas.Serialize();
    CHECK(!workspace.SetPanel("objects", "Removed Tools panel", error) && !error.empty());
    CHECK(!workspace.SetPanel("absent", "Assets", error) && !error.empty());
    CHECK(workspace.areas.Serialize() == before);
    CHECK(workspace.SetPanel("viewport", "Assets", error));
    CHECK(workspace.SetPanel("inspector", "Viewport", error));
    CHECK(workspace.areas.Find("inspector")->viewportId == 0);
}

void RealCornerSplitJoinAndRoundTrip()
{
    Host original;
    auto* area = original.Single("Streaming");
    int rect[4]{};
    BK_node_rect(area, rect);
    const int x = rect[0] + 3, y = rect[1] + rect[3] - 3;
    original.Drag(x, y, x + 260, y - 10);
    CHECK(original.nodes.size() == 2 && original.made == 1);
    CHECK(original.workspace.Panel("project/only") == "Streaming");
    CHECK(original.workspace.Panel("area/0") == "Streaming");
    std::string error;
    CHECK(original.workspace.SetPanel("area/0", "Audio Memory", error));
    original.Render();
    const auto saved = original.Save();
    Host restored;
    restored.Restore(saved);
    CHECK(restored.workspace.Panel("project/only") == "Streaming");
    CHECK(restored.workspace.Panel("area/0") == "Audio Memory");
    const auto roundTrip = restored.Save();
    if (roundTrip != saved)
        std::cerr << "Saved: " << saved << "\nRestored: " << roundTrip << '\n';
    CHECK(roundTrip == saved);
    CHECK(BK_area_join(restored.nodes.at("project/only"), restored.nodes.at("area/0")));
    restored.Render();
    CHECK(restored.closed == 1 && restored.nodes.size() == 1);
    CHECK(restored.workspace.Panel("area/0").empty());
    CHECK(restored.workspace.Panel("project/only") == "Streaming");
    Host again;
    again.Restore(restored.Save());
    CHECK(again.nodes.size() == 1 && again.workspace.Panel("project/only") == "Streaming");
}

void UnequalJoinRetainsRetiredSourcePanel()
{
    Host host;
    auto* left = host.Single("Assets");
    auto* right = BK_area_split(left, BK_AXIS_V, .5f);
    CHECK(right);
    host.Render();
    const std::string source = BK_get_str(right, "key");
    std::string error;
    CHECK(host.workspace.SetPanel(source, "Renderer resources", error));
    CHECK(BK_area_split(left, BK_AXIS_H, .75f));
    host.Render();
    CHECK(BK_area_join(left, right));
    host.Render();
    CHECK(host.workspace.Panel(source).empty());
    bool retained = false;
    for (const auto& state : host.workspace.areas.Areas())
        retained |= host.workspace.Panel(state.id) == "Renderer resources";
    CHECK(retained);
    Host restored;
    restored.Restore(host.Save());
}

void InvalidPersistenceIsAtomic()
{
    Host host;
    host.Single("Project Status");
    const auto good = host.Save();
    const auto document = Json::parse(good);
    std::vector<Json> invalid;
    auto bad = document;
    bad.erase("projectPanels");
    invalid.push_back(bad);
    bad = document;
    bad["projectPanels"]["project/only"] = "Tools";
    invalid.push_back(bad);
    bad["projectPanels"]["project/only"] = 1;
    invalid.push_back(bad);
    bad = document;
    bad["projectPanels"]["foreign"] = "Assets";
    invalid.push_back(bad);
    bad = document;
    bad["projectPanels"]["project/only"] = "Viewport";
    invalid.push_back(bad);
    bad = document;
    bad["nodeIds"][0] = "foreign";
    invalid.push_back(bad);
    bad = document;
    bad["layout"]["areas"][0]["v"][0] = 99999;
    invalid.push_back(bad);
    bad = document;
    bad["layout"]["areas"][0]["full"] = 1;
    invalid.push_back(bad);
    std::string error;
    for (const auto& candidate : invalid)
    {
        CHECK(!host.workspace.Restore(candidate.dump(), error) && !error.empty());
        CHECK(host.workspace.Serialize() == good);
    }
    for (const auto& text : {std::string("{bad"), std::string("a\0b", 3), std::string(1024 * 1024 + 1, ' ')})
    {
        CHECK(!host.workspace.Restore(text, error) && !error.empty());
        CHECK(host.workspace.Serialize() == good);
    }
    CHECK(!host.workspace.Capture(host.screen, {}, error));
    CHECK(host.workspace.Serialize() == good);
    const auto nodes = host.nodes;
    CHECK(!host.workspace.RestoreScreen(host.screen, host.nodes, error));
    CHECK(host.nodes == nodes && BK_node_child_count(host.screen) == 1);
}

std::string Grid(int count)
{
    const int columns = count == 8 ? 4 : 8, rows = count / columns;
    Workspace model;
    Json layout{{"bui_screen", 1}, {"size", {Width, Height}}, {"verts", Json::array()}, {"areas", Json::array()}};
    Json ids = Json::array(), panels = Json::object();
    for (int row = 0; row <= rows; ++row)
        for (int column = 0; column <= columns; ++column)
            layout["verts"].push_back({column * (Width - 1) / columns, row * (Height - 1) / rows});
    std::string error;
    for (int index = 0; index < count; ++index)
    {
        const auto id = "grid/" + std::to_string(index);
        const auto panel = index < 8 ? "Viewport" : "Assets";
        CHECK(model.Add(id, panel, error));
        ids.push_back(id);
        panels[id] = panel;
        const int bottom = (index / columns) * (columns + 1) + index % columns;
        layout["areas"].push_back({{"v", {bottom, bottom + columns + 1, bottom + columns + 2, bottom + 1}}});
    }
    return Json{{"version", 3},
                {"editors", Json::parse(model.areas.Serialize())},
                {"nodeIds", ids},
                {"layout", layout},
                {"projectPanels", panels}}
        .dump();
}

void CapacityRejectionKeepsGeometryAndAssignments()
{
    for (const int count : {8, 32})
    {
        Host host;
        host.Restore(Grid(count));
        const auto before = host.Save();
        const std::string id = count == 8 ? "grid/0" : "grid/8";
        CHECK(!BK_area_split(host.nodes.at(id), BK_AXIS_V, .5f));
        if (count == 8)
            CHECK(!host.errors.empty());
        host.errors.clear();
        host.Render();
        CHECK(host.Save() == before);
        CHECK(host.nodes.size() == static_cast<size_t>(count) && host.made == 0 && host.closed == 0);
        std::string error;
        CHECK(!host.workspace.Add("overflow", count == 8 ? "Viewport" : "Controls", error));
        CHECK(!error.empty() && host.workspace.Serialize() == before);
    }
}
} // namespace

int main()
{
    try
    {
        DefaultsAndSelections();
        RealCornerSplitJoinAndRoundTrip();
        UnequalJoinRetainsRetiredSourcePanel();
        InvalidPersistenceIsAtomic();
        CapacityRejectionKeepsGeometryAndAssignments();
        std::cout << "Native panel workspace: 5 checks passed\n";
        return 0;
    }
    catch (const std::exception& error)
    {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
