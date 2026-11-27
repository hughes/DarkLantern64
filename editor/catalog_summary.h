#pragma once

#include <nlohmann/json.hpp>
#include <string_view>
#include <utility>

namespace dl64
{
// Routine editor inspection carries catalog identity and availability, while
// explicit streaming/renderer queries retain their complete diagnostic data.
// Build the summary from selected fields so omitted witnesses are never copied.
inline nlohmann::json CatalogSummary(const nlohmann::json& catalog)
{
    using Json = nlohmann::json;
    if (!catalog.is_object())
        return catalog;
    Json result = Json::object();
    for (const auto& [key, value] : catalog.items())
    {
        if (key != "levels" || !value.is_array())
        {
            result[key] = value;
            continue;
        }
        auto& levels = result[key] = Json::array();
        for (const auto& level : value)
        {
            if (!level.is_object())
            {
                levels.push_back(level);
                continue;
            }
            Json entry = Json::object();
            for (const auto& [field, metadata] : level.items())
            {
                if (field != "streaming" || !metadata.is_object())
                {
                    entry[field] = metadata;
                    continue;
                }
                Json streaming = Json::object();
                for (const char* name :
                     {"mission_manifest", "mission_manifest_sha256", "visibility", "bundle_id", "native_play_supported",
                      "native_play_reason", "preview_mode", "runtime_preview_supported", "status"})
                    if (metadata.contains(name))
                        streaming[name] = metadata.at(name);
                const auto count = [&](const char* name)
                {
                    const auto found = metadata.find(name);
                    return found != metadata.end() && found->is_array() ? found->size() : 0;
                };
                streaming["region_count"] = count("regions");
                streaming["working_set_count"] = count("working_sets");
                streaming["details_omitted"] = true;
                entry[field] = std::move(streaming);
            }
            levels.push_back(std::move(entry));
        }
    }
    return result;
}
} // namespace dl64
