struct NativeResourceEntry
{
    std::string uri;
    std::optional<TextureHandle> handle;
};
struct NativeResourcePreview
{
    std::string signature, error;
    int width = 0, height = 0, sourceWidth = 0, sourceHeight = 0, channels = 0;
    bool floating = false, linear = false;
    std::vector<unsigned char> rgba;
};
std::map<std::string, NativeResourcePreview> nativeResourcePreviews_;
std::set<std::string> nativeResourceUsed_;
std::string nativeResourceSelection_, nativeResourceFilter_, nativeResourceChannel_ = "color", nativeResourceError_;
std::string nativeResourceScene_;
int nativeResourcePage_ = 0, nativeResourcePreviewEdge_ = 320;
double nativeResourceZoom_ = 1, nativeResourcePanX_ = .5, nativeResourcePanY_ = .5, nativeResourceExposure_ = 0;
bool nativeResourceLinearDisplay_ = true;

static bool NativeResourceImageUri(const std::string& value)
{
    if (!value.starts_with("file://"))
        return false;
    const auto end = value.find('#');
    auto extension = fs::path(value.substr(0, end)).extension().string();
    std::transform(extension.begin(), extension.end(), extension.begin(),
                   [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    return std::set<std::string>{".png", ".jpg", ".jpeg", ".bmp", ".tga", ".gif",
                                 ".hdr", ".exr", ".webp", ".pnm", ".ppm", ".pgm"}
        .contains(extension);
}
static void NativeResourceSourceUris(const Json& value, std::set<std::string>& uris)
{
    if (value.is_object() || value.is_array())
        for (const auto& row : value)
            NativeResourceSourceUris(row, uris);
    else if (value.is_string())
    {
        const auto& text = value.get_ref<const std::string&>();
        if (NativeResourceImageUri(text))
            uris.insert(text);
    }
}
std::vector<NativeResourceEntry> NativeResourceEntries()
{
    auto& assets = engine_.GetAssetMgr();
    std::map<std::string, std::optional<TextureHandle>> entries;
    for (const auto& [handle, uri] : assets.GetTextureSrcMap())
    {
        auto& selected = entries[uri];
        if (!selected || handle > *selected)
            selected = handle;
    }
    // Async renderer-only textures may have no retained CPU handle. The
    // cooked scene still names their exact source files under this asset root.
    try
    {
        std::set<std::string> sources;
        NativeResourceSourceUris(ReadJson(assets.GetBasePath() / scenePath_), sources);
        for (const auto& uri : sources)
            entries.try_emplace(uri, std::nullopt);
        nativeResourceError_.clear();
    }
    catch (const std::exception& error)
    {
        nativeResourceError_ = std::string("Cooked source inventory unavailable: ") + error.what();
    }
    std::vector<NativeResourceEntry> result;
    for (const auto& [uri, handle] : entries)
        result.push_back({uri, handle});
    return result;
}
static float NativeResourceSrgb(float value)
{
    value = std::max(0.f, value);
    return value <= .0031308f ? 12.92f * value : 1.055f * std::pow(value, 1.f / 2.4f) - .055f;
}
std::string NativeResourceVersion(const NativeResourceEntry& entry)
{
    std::ostringstream version;
    version << entry.uri;
    if (entry.handle)
    {
        const auto& image = engine_.GetAssetMgr().GetTexture(*entry.handle);
        version << ':' << *entry.handle << ':' << image.data << ':' << image.width << ':' << image.height << ':'
                << image.channels << ':' << static_cast<int>(image.format) << ':' << static_cast<int>(image.colorSpace);
    }
    else if (entry.uri.starts_with("file://"))
    {
        const auto parsed = ParseUri(entry.uri);
        const auto path = engine_.GetAssetMgr().GetBasePath() / parsed.path;
        std::error_code error;
        const auto modified = fs::last_write_time(path, error);
        if (!error)
            version << ':' << modified.time_since_epoch().count();
        const auto bytes = fs::file_size(path, error);
        if (!error)
            version << ':' << bytes;
    }
    version << ':' << nativeResourceChannel_ << ':' << nativeResourceLinearDisplay_ << ':' << nativeResourceExposure_
            << ':' << nativeResourceZoom_ << ':' << nativeResourcePanX_ << ':' << nativeResourcePanY_;
    return version.str();
}
void NativeResourceConvert(NativeResourcePreview& result, const TextureAsset& image, int edge)
{
    result.sourceWidth = image.width;
    result.sourceHeight = image.height;
    result.channels = image.channels;
    result.floating = image.format == TextureDataFormat::F32;
    result.linear = result.floating || image.channels < 3 || image.colorSpace == ColorSpace::Linear;
    if (!image.data || image.width <= 0 || image.height <= 0 || image.channels < 1 || image.channels > 4)
    {
        result.error = "Source pixels are unavailable or have unsupported dimensions/channels.";
        return;
    }
    const auto samples = uint64_t(image.width) * uint64_t(image.height) * uint64_t(image.channels);
    if (samples > (uint64_t(1) << 32))
    {
        result.error = "Source dimensions exceed the CPU inspection limit.";
        return;
    }
    const double scale = std::min(1., double(edge) / std::max(image.width, image.height));
    result.width = std::max(1, static_cast<int>(std::llround(image.width * scale)));
    result.height = std::max(1, static_cast<int>(std::llround(image.height * scale)));
    result.rgba.resize(size_t(result.width) * size_t(result.height) * 4);
    const auto channel = [&](size_t pixel, int component)
    {
        if (component >= image.channels)
            return component == 3 ? 1.f : 0.f;
        const size_t index = pixel * size_t(image.channels) + size_t(component);
        const float value = result.floating ? static_cast<const float*>(image.data)[index]
                                            : static_cast<const unsigned char*>(image.data)[index] / 255.f;
        return std::isfinite(value) ? value : 0.f;
    };
    const float gain = static_cast<float>(std::exp2(nativeResourceExposure_));
    for (int y = 0; y < result.height; ++y)
        for (int x = 0; x < result.width; ++x)
        {
            const double u = nativeResourcePanX_ + ((x + .5) / result.width - .5) / nativeResourceZoom_;
            const double v = nativeResourcePanY_ + ((y + .5) / result.height - .5) / nativeResourceZoom_;
            const float checker = ((x / 8 + y / 8) & 1) ? .32f : .18f;
            const size_t destination = (size_t(y) * size_t(result.width) + size_t(x)) * 4;
            float values[4] = {checker, checker, checker, 1};
            if (u >= 0 && v >= 0 && u < 1 && v < 1)
            {
                const int sx = std::min(image.width - 1, static_cast<int>(u * image.width));
                const int sy = std::min(image.height - 1, static_cast<int>(v * image.height));
                const size_t pixel = size_t(sy) * size_t(image.width) + size_t(sx);
                for (int c = 0; c < 4; ++c)
                    values[c] = channel(pixel, c);
                if (nativeResourceChannel_ != "color")
                {
                    const int selected = nativeResourceChannel_ == "r"   ? 0
                                         : nativeResourceChannel_ == "g" ? 1
                                         : nativeResourceChannel_ == "b" ? 2
                                                                         : 3;
                    const float value = values[selected];
                    values[0] = values[1] = values[2] = value;
                    values[3] = 1;
                }
                for (int c = 0; c < 3; ++c)
                {
                    if (result.linear && nativeResourceChannel_ != "a")
                    {
                        values[c] *= gain;
                        if (nativeResourceLinearDisplay_)
                            values[c] = NativeResourceSrgb(values[c]);
                    }
                    values[c] = std::clamp(values[c], 0.f, 1.f);
                }
                const float alpha = std::clamp(values[3], 0.f, 1.f);
                for (int c = 0; c < 3; ++c)
                    values[c] = values[c] * alpha + checker * (1 - alpha);
            }
            for (int c = 0; c < 3; ++c)
                result.rgba[destination + c] =
                    static_cast<unsigned char>(std::lround(std::clamp(values[c], 0.f, 1.f) * 255));
            result.rgba[destination + 3] = 255;
        }
}
NativeResourcePreview& NativeResourceImage(const NativeResourceEntry& entry, int edge)
{
    const auto key = entry.uri + "|" + std::to_string(edge);
    nativeResourceUsed_.insert(key);
    auto& result = nativeResourcePreviews_[key];
    const auto signature = NativeResourceVersion(entry);
    if (result.signature == signature)
        return result;
    result = NativeResourcePreview{};
    result.signature = signature;
    // A selected full preview can supply its small thumbnail without decoding again.
    if (edge == 80)
    {
        const auto full = nativeResourcePreviews_.find(entry.uri + "|" + std::to_string(nativeResourcePreviewEdge_));
        if (full != nativeResourcePreviews_.end() && full->first != key && full->second.signature == signature &&
            !full->second.rgba.empty())
        {
            const auto& source = full->second;
            result.sourceWidth = source.sourceWidth;
            result.sourceHeight = source.sourceHeight;
            result.channels = source.channels;
            result.floating = source.floating;
            result.linear = source.linear;
            const double scale = std::min(1., double(edge) / std::max(source.width, source.height));
            result.width = std::max(1, int(std::llround(source.width * scale)));
            result.height = std::max(1, int(std::llround(source.height * scale)));
            result.rgba.resize(size_t(result.width) * size_t(result.height) * 4);
            for (int y = 0; y < result.height; ++y)
                for (int x = 0; x < result.width; ++x)
                {
                    const size_t from =
                        (size_t(std::min(source.height - 1, y * source.height / result.height)) * size_t(source.width) +
                         size_t(std::min(source.width - 1, x * source.width / result.width))) *
                        4;
                    const size_t to = (size_t(y) * size_t(result.width) + size_t(x)) * 4;
                    std::copy_n(source.rgba.data() + from, 4, result.rgba.data() + to);
                }
            return result;
        }
    }
    TextureAsset image{};
    // Borrow existing AssetMgr pixels only while producing this bounded copy.
    if (entry.handle)
    {
        image = engine_.GetAssetMgr().GetTexture(*entry.handle);
        if (image.data)
        {
            NativeResourceConvert(result, image, edge);
            return result;
        }
    }
    if (!entry.uri.starts_with("file://"))
    {
        result.error = "No CPU source pixels are retained for this resource.";
        return result;
    }
    try
    {
        const auto uri = ParseUri(entry.uri);
        const auto path = engine_.GetAssetMgr().GetBasePath() / uri.path;
        int width = 0, height = 0, channels = 0;
        if (!stbi_info(path.string().c_str(), &width, &height, &channels))
        {
            const auto* reason = stbi_failure_reason();
            result.error = std::string("Source decoder: ") + (reason ? reason : "unsupported or missing image");
            return result;
        }
        const bool floating = stbi_is_hdr(path.string().c_str()) != 0;
        const uint64_t decodedBytes =
            width > 0 && height > 0 ? uint64_t(width) * uint64_t(height) * 4 * (floating ? sizeof(float) : 1) : 0;
        if (!decodedBytes || decodedBytes > 128u * 1024u * 1024u)
        {
            result.error =
                "Temporary source decoding is limited to 128 MiB; full-size decoded pixels are not retained.";
            return result;
        }
        std::unique_ptr<void, decltype(&stbi_image_free)> owned(
            floating ? static_cast<void*>(stbi_loadf(path.string().c_str(), &width, &height, &channels, 4))
                     : static_cast<void*>(stbi_load(path.string().c_str(), &width, &height, &channels, 4)),
            stbi_image_free);
        if (!owned)
        {
            const auto* reason = stbi_failure_reason();
            result.error = std::string("Source decoder: ") + (reason ? reason : "decode failed");
            return result;
        }
        image = {width,
                 height,
                 4,
                 owned.get(),
                 floating ? TextureDataFormat::F32 : TextureDataFormat::U8,
                 uri.fragment == "srgb" ? ColorSpace::sRGB : ColorSpace::Linear};
        NativeResourceConvert(result, image, edge);
        // owned frees a temporary decode here; only the bounded RGBA result survives.
    }
    catch (const std::exception& error)
    {
        result.error = error.what();
    }
    return result;
}
BKNode* NativeResourceCanvas(BKNode* parent, const NativeResourcePreview& preview, int edge)
{
    if (preview.rgba.empty())
    {
        nativeUi_.Label(parent, preview.error.empty() ? "No CPU preview available." : preview.error);
        return nullptr;
    }
    auto* canvas = nativeUi_.Node(parent, "canvas");
    BK_geom_set(canvas, "reqwidth", edge);
    BK_geom_set(canvas, "reqheight", edge);
    const float coordinates[4] = {0, 0, float(edge), float(edge)};
    BKCanvasItem image{};
    image.type = BK_ITEM_IMAGE;
    image.coords = coordinates;
    image.ncoords = 4;
    image.rgba = preview.rgba.data();
    image.iw = preview.width;
    image.ih = preview.height;
    image.fit = BK_FIT_CONTAIN;
    // The kit copies RGBA into an owned BKImBuf. Its node-tree destruction
    // frees both the CPU image and its BUI GPU image-cache key.
    BK_canvas_add_item(canvas, &image);
    return canvas;
}
void BuildNativeResources()
{
    auto* body = NativePanel("Renderer resources");
    if (!body)
    {
        nativeResourcePreviews_.clear();
        nativeResourceUsed_.clear();
        return;
    }
    if (nativeResourceScene_ != source_.generic_string())
    {
        nativeResourceScene_ = source_.generic_string();
        nativeResourcePreviews_.clear();
        nativeResourceSelection_.clear();
        nativeResourcePage_ = 0;
    }
    nativeResourceUsed_.clear();
    const auto entries = NativeResourceEntries();
    nativeUi_.Label(body, "Texture source browser");
    nativeUi_.Label(body,
                    "CPU asset snapshots and cooked texture files. This browser does not read GPU render targets.");
    nativeUi_.Text(body,
                   [this]
                   {
                       return "Preview entities: " +
                              std::to_string(std::count(engine_.GetActiveScene().alive.begin(),
                                                        engine_.GetActiveScene().alive.end(), true)) +
                              "; scene materials: " + std::to_string(engine_.GetActiveScene().materials.size());
                   });
    nativeUi_.Entry(
        body, "Filter URI", [this] { return nativeResourceFilter_; },
        [this](const std::string& value)
        {
            nativeResourceFilter_ = value;
            nativeResourcePage_ = 0;
        });
    nativeUi_.Button(body, "Refresh CPU previews",
                     [this]
                     {
                         nativeResourcePreviews_.clear();
                         RebuildNativeUi();
                     });
    if (!nativeResourceError_.empty())
        nativeUi_.Label(body, nativeResourceError_);
    if (nativeResourceSelection_.empty() && !entries.empty())
        nativeResourceSelection_ = entries.front().uri;
    const auto selected = std::find_if(entries.begin(), entries.end(),
                                       [this](const auto& entry) { return entry.uri == nativeResourceSelection_; });
    if (selected != entries.end())
    {
        auto* detail = nativeUi_.Section(body, "Selected texture");
        nativeUi_.Entry(
            detail, "Source URI (copy)", [this] { return nativeResourceSelection_; }, [](const std::string&) {});
        nativeUi_.Choice(
            detail, "Channels",
            {{"color", "Color + alpha"}, {"r", "Red"}, {"g", "Green"}, {"b", "Blue"}, {"a", "Alpha"}}, [this]
            { return nativeResourceChannel_; }, [this](const std::string& value) { nativeResourceChannel_ = value; });
        nativeUi_.Toggle(
            detail, "Display linear values as sRGB", [this] { return nativeResourceLinearDisplay_; },
            [this](bool value) { nativeResourceLinearDisplay_ = value; });
        nativeUi_.Number(
            detail, "Linear exposure (stops)", [this] { return nativeResourceExposure_; },
            [this](double value) { nativeResourceExposure_ = value; }, -12, 12, .25, 2);
        auto* view = nativeUi_.Section(detail, "Preview view", false);
        nativeUi_.Number(
            view, "Zoom", [this] { return nativeResourceZoom_; }, [this](double value) { nativeResourceZoom_ = value; },
            1, 32, .25, 2);
        nativeUi_.Number(
            view, "Horizontal center", [this] { return nativeResourcePanX_; },
            [this](double value) { nativeResourcePanX_ = value; }, 0, 1, .025, 3);
        nativeUi_.Number(
            view, "Vertical center", [this] { return nativeResourcePanY_; },
            [this](double value) { nativeResourcePanY_ = value; }, 0, 1, .025, 3);
        nativeUi_.Choice(
            view, "Preview pixels", {{"160", "160"}, {"240", "240"}, {"320", "320"}, {"512", "512"}},
            [this] { return std::to_string(nativeResourcePreviewEdge_); },
            [this](const std::string& value) { nativeResourcePreviewEdge_ = std::stoi(value); });
        nativeUi_.Button(view, "Fit / reset view",
                         [this]
                         {
                             nativeResourceZoom_ = 1;
                             nativeResourcePanX_ = nativeResourcePanY_ = .5;
                             nativeResourceExposure_ = 0;
                         });
        const auto& preview = NativeResourceImage(*selected, nativeResourcePreviewEdge_);
        NativeResourceCanvas(detail, preview, nativeResourcePreviewEdge_);
        if (preview.sourceWidth > 0)
        {
            nativeUi_.Label(detail, std::to_string(preview.sourceWidth) + " x " + std::to_string(preview.sourceHeight) +
                                        "; " + std::to_string(preview.channels) + " channels; " +
                                        (preview.floating ? "F32" : "U8") + "; " +
                                        (preview.linear ? "linear sampling" : "sRGB storage"));
            const uint64_t bytes = uint64_t(preview.sourceWidth) * uint64_t(preview.sourceHeight) *
                                   uint64_t(preview.channels) * (preview.floating ? sizeof(float) : 1);
            nativeUi_.Label(detail, "CPU source footprint: " + std::to_string(bytes) +
                                        " bytes. Bounded display copy: " + std::to_string(preview.width) + " x " +
                                        std::to_string(preview.height) + ".");
        }
    }
    else if (!entries.empty())
        nativeUi_.Label(body, "The selected resource is no longer loaded; choose a texture below.");
    std::vector<NativeResourceEntry> filtered;
    for (const auto& entry : entries)
        if (nativeResourceFilter_.empty() || entry.uri.find(nativeResourceFilter_) != std::string::npos)
            filtered.push_back(entry);
    constexpr size_t pageSize = 24;
    const int pages = std::max(1, int((filtered.size() + pageSize - 1) / pageSize));
    nativeResourcePage_ = std::clamp(nativeResourcePage_, 0, pages - 1);
    nativeUi_.Label(body, std::to_string(filtered.size()) + " textures; page " +
                              std::to_string(nativeResourcePage_ + 1) + " / " + std::to_string(pages));
    auto* navigation = nativeUi_.Row(body);
    nativeUi_.Button(
        navigation, "Previous", [this] { --nativeResourcePage_; }, [this] { return nativeResourcePage_ > 0; });
    nativeUi_.Button(
        navigation, "Next", [this] { ++nativeResourcePage_; },
        [this, pages] { return nativeResourcePage_ + 1 < pages; });
    const size_t begin = size_t(nativeResourcePage_) * pageSize;
    for (size_t index = begin; index < std::min(filtered.size(), begin + pageSize); ++index)
    {
        const auto& entry = filtered[index];
        auto* row = nativeUi_.Row(body);
        NativeResourceCanvas(row, NativeResourceImage(entry, 80), 80);
        auto* text = nativeUi_.Column(row);
        nativeUi_.Button(text, entry.uri == nativeResourceSelection_ ? "Selected" : "Inspect",
                         [this, uri = entry.uri]
                         {
                             nativeResourceSelection_ = uri;
                             nativeResourceZoom_ = 1;
                             nativeResourcePanX_ = nativeResourcePanY_ = .5;
                         });
        nativeUi_.Label(text, entry.uri);
        nativeUi_.Label(text, entry.handle ? "Retained CPU asset" : "Cooked source file");
    }
    if (filtered.empty())
        nativeUi_.Label(body, "No matching CPU or cooked texture sources.");
    for (auto it = nativeResourcePreviews_.begin(); it != nativeResourcePreviews_.end();)
        if (!nativeResourceUsed_.contains(it->first))
            it = nativeResourcePreviews_.erase(it);
        else
            ++it;
    nativeUi_.Label(body, "Preview copies are bounded to 24 thumbnails (80 px) and one selected image (512 px "
                          "maximum). Refresh after in-place pixel changes.");
    nativeUi_.Label(body,
                    "GPU-only intermediate images and async textures without a decodable cooked source are unavailable "
                    "here. No GPU readback is performed; source material editing remains in Inspector.");
}
