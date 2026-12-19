#include "catalog_summary.h"

#include <iostream>

using Json = nlohmann::json;

#define CHECK(value)                                                                                                   \
    do                                                                                                                 \
    {                                                                                                                  \
        if (!(value))                                                                                                  \
        {                                                                                                              \
            std::cerr << __LINE__ << ": " << #value << '\n';                                                           \
            return 1;                                                                                                  \
        }                                                                                                              \
    } while (0)

static Json Catalog()
{
    return {{"ok", true},
            {"bundle", {{"source", "content/level_bundle.json"}, {"source_sha256", "bundle-hash"}}},
            {"warnings", Json::array({{{"file", "unavailable.json"}, {"message", "Unavailable dependency"}}})},
            {"future_catalog_metadata", {{"revision", 3}, {"optional", nullptr}}},
            {"levels", Json::array({{{"file", "room.json"},
                                     {"title", "Room"},
                                     {"source_sha256", "room-hash"},
                                     {"in_bundle", false},
                                     {"bundle_id", nullptr},
                                     {"streaming", nullptr}},
                                    {{"file", "mission.json"},
                                     {"stem", "mission"},
                                     {"title", "Mission"},
                                     {"source", "content/mission.json"},
                                     {"source_sha256", "mission-hash"},
                                     {"in_bundle", true},
                                     {"bundle_id", "mission"},
                                     {"playable", true},
                                     {"authoring_profile", "streamed-mission"},
                                     {"runtime_format", "stream-mission-v1"},
                                     {"native_play_supported", false},
                                     {"test_starts", Json::array({{{"id", "west"}}})},
                                     {"future_level_metadata", {{"nested", Json::array({1, nullptr, "preserved"})}}},
                                     {"streaming",
                                      {{"mission_manifest", "content/mission.partition.json"},
                                       {"mission_manifest_sha256", "partition-hash"},
                                       {"visibility", "authored-sets"},
                                       {"bundle_id", "mission"},
                                       {"native_play_supported", false},
                                       {"native_play_reason", "ROM capacity exceeded"},
                                       {"preview_mode", "Full authoring scene"},
                                       {"runtime_preview_supported", false},
                                       {"status",
                                        {{"valid", false},
                                         {"portable_valid", true},
                                         {"rom_valid", false},
                                         {"error", "Capacity exceeded"},
                                         {"package_bytes", 1024},
                                         {"unknown_costs", Json::array({"Hardware timing"})}}},
                                       {"mission_document", {{"source", "mission.json"}}},
                                       {"mission_text", "full source"},
                                       {"regions", Json::array({{{"id", "west"}}, {{"id", "east"}}})},
                                       {"working_sets", Json::array({{{"anchor", "west"}}})},
                                       {"renderer_diagnostics", {{"full", true}}},
                                       {"bridge_diagnostics", {{"full", true}}}}}}})}};
}

static int MetadataAndAvailabilitySurvive()
{
    const auto catalog = Catalog();
    const auto summary = dl64::CatalogSummary(catalog);
    for (const auto& [key, value] : catalog.items())
        if (key != "levels")
            CHECK(summary.at(key) == value);
    CHECK(summary.at("levels").size() == catalog.at("levels").size());
    CHECK(summary.at("levels")[0] == catalog.at("levels")[0]);
    const auto& original = catalog.at("levels")[1];
    const auto& level = summary.at("levels")[1];
    for (const auto& [key, value] : original.items())
        if (key != "streaming")
            CHECK(level.at(key) == value);
    const auto& streaming = level.at("streaming");
    CHECK(streaming.at("mission_manifest_sha256") == "partition-hash");
    CHECK(streaming.at("visibility") == "authored-sets");
    CHECK(streaming.at("bundle_id") == "mission");
    CHECK(!streaming.at("native_play_supported").get<bool>());
    CHECK(!streaming.at("runtime_preview_supported").get<bool>());
    CHECK(streaming.at("native_play_reason") == "ROM capacity exceeded");
    CHECK(streaming.at("status") == original.at("streaming").at("status"));
    CHECK(streaming.at("region_count") == 2 && streaming.at("working_set_count") == 1);
    CHECK(streaming.at("details_omitted") == true);
    CHECK(!streaming.contains("mission_document") && !streaming.contains("mission_text"));
    CHECK(!streaming.contains("regions") && !streaming.contains("working_sets"));
    CHECK(!streaming.contains("renderer_diagnostics") && !streaming.contains("bridge_diagnostics"));
    return 0;
}

static int LargeWitnessesStayOutOfRoutineInspection()
{
    auto catalog = Catalog();
    auto& streaming = catalog["levels"][1]["streaming"];
    const auto smallSize = dl64::CatalogSummary(catalog).dump().size();
    const std::string payload(4096, 'X');
    Json rows = Json::array();
    for (int index = 0; index < 256; ++index)
        rows.push_back({{"id", index}, {"geometry_and_witness_data", payload}});
    streaming["regions"] = rows;
    streaming["working_sets"] = rows;
    streaming["mission_document"] = {{"entities", rows}};
    streaming["mission_text"] = payload;
    streaming["renderer_diagnostics"] = {{"models", rows}};
    streaming["bridge_diagnostics"] = {{"witnesses", rows}};
    streaming["future_large_stream_diagnostics"] = rows;
    const auto originalBytes = catalog.dump();
    const auto summary = dl64::CatalogSummary(catalog);
    const auto summaryBytes = summary.dump();
    CHECK(originalBytes.size() > 5 * 1024 * 1024);
    CHECK(summaryBytes.size() < smallSize + 32);
    CHECK(summaryBytes.find(payload) == std::string::npos);
    CHECK(summary.at("levels")[1].at("streaming").at("region_count") == 256);
    CHECK(summary.at("levels")[1].at("streaming").at("working_set_count") == 256);
    CHECK(!summary.at("levels")[1].at("streaming").contains("future_large_stream_diagnostics"));
    CHECK(catalog.dump() == originalBytes);
    return 0;
}

static int NullsAndMissingFieldsRemainHonest()
{
    CHECK(dl64::CatalogSummary(nullptr).is_null());
    CHECK(dl64::CatalogSummary(Json::object()).empty());
    auto catalog = Catalog();
    auto& streaming = catalog["levels"][1]["streaming"];
    streaming["bundle_id"] = nullptr;
    streaming["status"] = nullptr;
    streaming.erase("regions");
    streaming.erase("working_sets");
    const auto summary = dl64::CatalogSummary(catalog);
    const auto& streamSummary = summary.at("levels")[1].at("streaming");
    CHECK(streamSummary.at("bundle_id").is_null() && streamSummary.at("status").is_null());
    CHECK(summary.at("levels")[0].at("streaming").is_null());
    CHECK(streamSummary.at("region_count") == 0 && streamSummary.at("working_set_count") == 0);
    return 0;
}

int main()
{
    CHECK(MetadataAndAvailabilitySurvive() == 0);
    CHECK(LargeWitnessesStayOutOfRoutineInspection() == 0);
    CHECK(NullsAndMissingFieldsRemainHonest() == 0);
    std::cout << "Catalog summary: metadata and status preserved; large diagnostics omitted; source unchanged\n";
    return 0;
}
