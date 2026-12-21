// The generated spotlight and receiver are preview handles only. Their
// coordinates belong to one record in the canonical level, including undo.
std::map<std::string, EntityId> projectorProxies_;
std::string activeProjector_;
std::optional<EntityId> projectorHandle_;
glm::vec3 projectorOrigin_{};
bool projectorOpen_ = false, projectorGuides_ = false;

bool SupportsProjectors() const
{
    return !document_.contains("authoring_profile") && streamDraft_.is_null() &&
           source_ != root_/"content/meridian.json";
}

static Json ProjectorDefaults()
{
    return {{"pattern","rose"}, {"color",{.63,.77,1.}}, {"width",3.5}, {"height",5.},
            {"position",{-3.,4.,0.}}, {"target",{0.,0.,0.}}, {"intensity",1.},
            {"shaft",.45}, {"dust",.35}, {"shadow",.72}, {"softness",.65}};
}

Json Projector(const std::string& id) const
{
    auto result = ProjectorDefaults();
    if (document_.contains("projectors"))
        for (const auto& row : document_.at("projectors"))
            if (row.at("id")==id) { result.update(row); break; }
    return result;
}

void PatchProjector(Json& light, const Json& patch) const
{
    if (!patch.is_object()) throw std::runtime_error("Expected projected light properties");
    for (const auto& [key,value] : patch.items())
    {
        if (key=="position" || key=="target") CheckVector(value,key,-1024,1024);
        else if (key=="color") CheckVector(value,key,0,1);
        else if (key=="pattern" || key=="texture")
        {
            if (!value.is_string()) throw std::runtime_error("Expected a window pattern or material ID");
        }
        else if (key=="open_intensity" && value.is_null()) { light.erase(key); continue; }
        else
        {
            const bool size = key=="width" || key=="height";
            const bool power = key=="intensity" || key=="open_intensity";
            if (!size && !power && key!="shaft" && key!="dust" && key!="shadow" && key!="softness")
                throw std::runtime_error("Unknown projected light property: "+key);
            if (!value.is_number() || !std::isfinite(value.get<double>()) ||
                value < (size ? .25 : 0.) || value > (size ? 32. : power ? 4. : 1.))
                throw std::runtime_error("Out of range: "+key);
        }
        light[key] = value;
    }
    if (Vector(light.at("position")).y <= Vector(light.at("target")).y + .25f)
        throw std::runtime_error("Place the light more than 0.25 m above the receiving floor.");
    const auto pattern = light.value("pattern","rose");
    if (pattern=="material")
    {
        for (const auto& material : ResolvedDefinitions("materials"))
            if (material.contains("texture") && material.at("id")==light.value("texture","")) return;
        throw std::runtime_error("Choose a textured material for this window.");
    }
    if (pattern!="clear" && pattern!="rose" && pattern!="lattice")
        throw std::runtime_error("Unknown projected light pattern");
    if (patch.contains("texture")) throw std::runtime_error("Choose the material pattern to use a texture.");
    light.erase("texture");
}

void BindProjectors(Scene& scene)
{
    projectorProxies_.clear();
    projectorHandle_.reset();
    if (document_.contains("projectors"))
        for (auto id : scene.AliveEntities())
            if (scene.names[id].starts_with("Projector ") || scene.names[id].starts_with("Receiver "))
                projectorProxies_[scene.names[id]]=id;
    if (!Projector(activeProjector_).contains("id")) activeProjector_.clear();
}

void SelectProjector(const std::string& id, const std::string& field)
{
    if (field!="position" && field!="target")
        throw std::runtime_error("Select the position or target handle");
    const auto key = (field=="position" ? "Projector " : "Receiver ")+id;
    if (!scene_ || !projectorProxies_.contains(key))
        throw std::runtime_error("Refresh the preview before moving the light.");
    ClearStreamBoundsHandle();
    selection_.clear();
    selected_.clear();
    activeProjector_ = id;
    projectorGuides_ = true;
    projectorHandle_ = projectorProxies_.at(key);
    projectorOrigin_ = scene_->transforms[*projectorHandle_].position;
    engine_.SetEditorTransformMode(TransformMode::Translate);
    engine_.SetEditorSelection(*projectorHandle_);
}

Json ProjectorCommand(const std::string& op, const Json& args)
{
    if (Busy() || engine_.IsPlaying()) throw std::runtime_error("Return to idle Edit mode first.");
    if (!SupportsProjectors()) throw std::runtime_error("Projected lights require an ordinary resident level.");
    auto rows = document_.value("projectors", Json::array());
    bool add = op=="add_projector", remove = op=="delete_projector";
    auto used = UsedIds();
    auto id = add ? NewId(args,"id","window",used) : args.at("id").get<std::string>();
    auto row = std::find_if(rows.begin(),rows.end(),[&](const Json& entry){ return entry.at("id")==id; });
    if (!add && row==rows.end()) throw std::runtime_error("Unknown projected light: "+id);
    if (op=="select_projector")
    {
        auto field = args.value("handle","position");
        SelectProjector(id,field);
        return {{"id",id},{"handle",field},{"projector",Projector(id)}};
    }
    Json light = add ? ProjectorDefaults() : *row;
    if (add)
    {
        if (rows.size()>=4) throw std::runtime_error("A level supports four projected lights.");
        light["id"]=id;
        for (const auto& entity : document_.at("entities"))
            if (entity.at("kind")=="spawn")
            {
                auto p = Vector(entity.at("transform").at("position"));
                float yaw = glm::radians(Vector(entity.at("transform").at("rotation")).y);
                light["target"]={p.x+4*std::sin(yaw),p.y,p.z+4*std::cos(yaw)};
                light["position"]={p.x-3*std::cos(yaw),p.y+4,p.z+3*std::sin(yaw)};
                break;
            }
    }
    const auto before = light;
    if (remove) rows.erase(row);
    else
    {
        PatchProjector(light,add ? args.value("patch",Json::object()) : args.at("patch"));
        CheckVector(light.at("position"),"position",-1024,1024);
        CheckVector(light.at("target"),"target",-1024,1024);
        if (add) rows.push_back(light);
        else *row=light;
    }
    ObserveDocument();
    if (!document_.contains("environment")) document_["environment"]=DefaultEnvironment();
    if (rows.empty()) document_.erase("projectors");
    else document_["projectors"]=rows;
    if (activeProjector_!=id || remove) projectorHandle_.reset();
    activeProjector_ = remove ? "" : id;
    if (add || remove || before.value("pattern","rose")!=light.value("pattern","rose") ||
        before.value("texture","")!=light.value("texture",""))
    {
        structureDirty_=true;
        lastPreviewDraft_.clear();
    }
    UpdateAuthorDirty();
    if (!DeferHistory()) history_.Commit(AuthorSnapshot(),op);
    return {{"id",id},{"projector",remove ? Json(nullptr) : Projector(id)},{"dirty",dirty_}};
}

void SetProjector(const std::string& id, const Json& patch)
{
    ProjectorCommand("set_projector",{{"id",id},{"patch",patch}});
}

void SyncProjectors(Scene& scene, bool edit, bool open)
{
    if (projectorProxies_.empty()) return;
    for (const auto& [name,source] : projectorProxies_)
    {
        if (!name.starts_with("Projector ") || source>=scene.spotLights.size() || !scene.spotLights[source]) continue;
        auto& spot = *scene.spotLights[source];
        const auto id = name.substr(10);
        auto light = Projector(id);
        if (!light.contains("id") || !projectorProxies_.contains("Receiver "+id)) { spot.color.w=0; continue; }
        const auto receiver = projectorProxies_.at("Receiver "+id);
        if (edit && id==activeProjector_ && projectorHandle_)
        {
            const auto current = scene.transforms[*projectorHandle_].position;
            const char* field = source==*projectorHandle_ ? "position" : "target";
            if (glm::length(current-projectorOrigin_)>.00001f)
            {
                // Only the last sample of a drag belongs to history.
                Json patch = {{field,{current.x,current.y,current.z}}};
                try
                {
                    if (!engine_.IsTransformGestureActive()) SetProjector(id,patch);
                    light.update(patch);
                }
                catch (const std::exception& error) { status_=error.what(); }
            }
        }
        auto& from = scene.transforms[source];
        from.position = Vector(light.at("position"));
        const auto target = Vector(light.at("target"));
        scene.transforms[receiver].position = target;
        if (edit && id==activeProjector_ && projectorHandle_ && !engine_.IsTransformGestureActive())
            projectorOrigin_=scene.transforms[*projectorHandle_].position;
        const auto d = target-from.position;
        float dist = std::max(glm::length(d),.01f);
        from.rotation = glm::quat(glm::vec3(std::atan2(d.y,std::hypot(d.x,d.z)),std::atan2(-d.x,-d.z),0));
        auto size = std::max(light.value("width",0.f),light.value("height",0.f));
        float power = light.value("intensity",1.f);
        if (open) power = light.value("open_intensity",power);
        spot.color = glm::vec4(Vector(light.at("color")),power*dist*dist*1.6f);
        spot.range = size+dist;
        spot.outerConeAngle = std::min(80.f,glm::degrees(std::atan2(.5f*size,dist)));
        spot.innerConeAngle = .72f*spot.outerConeAngle;
        spot.castShadows = light.value("shadow",0.f)>0;
    }
}

void DrawProjectors(Scene& scene, DebugRenderer& renderer)
{
    if (engine_.IsPlaying() || !projectorGuides_) return;
    for (const auto& [name,source] : projectorProxies_)
    {
        if (!name.starts_with("Projector ")) continue;
        auto id = name.substr(10);
        auto light = Projector(id);
        if (!light.contains("id") || !projectorProxies_.contains("Receiver "+id)) continue;
        auto p=scene.transforms[source].position, q=scene.transforms[projectorProxies_.at("Receiver "+id)].position;
        q.y+=.025f;
        glm::vec3 v(q.x-p.x,0,q.z-p.z);
        v = glm::length(v)>.001f ? glm::normalize(v) : glm::vec3(0,0,1);
        glm::vec3 u(v.z,0,-v.x);
        u *= light.at("width").get<float>()*.5f;
        v *= light.at("height").get<float>()*.5f;
        glm::vec3 corners[] = {q-u-v,q+u-v,q+u+v,q-u+v};
        glm::vec4 color = activeProjector_==id ? glm::vec4(1,.74,.22,1) : glm::vec4(.45,.8,1,1);
        renderer.DrawDebugWireSphere(p,.13f,color,12);
        renderer.DrawDebugWireSphere(q,.1f,color,12);
        const auto offset = p-q;
        renderer.DrawDebugLine(p,q,color);
        for (int i=0;i<4;++i)
        {
            renderer.DrawDebugLine(corners[i]+offset,corners[i],color);
            renderer.DrawDebugLine(corners[i]+offset,corners[(i+1)%4]+offset,color);
            renderer.DrawDebugLine(corners[i],corners[(i+1)%4],color);
        }
    }
}

std::string CurrentProjector() const
{
    if (Projector(activeProjector_).contains("id")) return activeProjector_;
    if (!document_.contains("projectors") || document_.at("projectors").empty()) return {};
    return document_.at("projectors").front().at("id");
}

void CopyProjector(const std::string& id)
{
    auto patch = Projector(id);
    patch.erase("id");
    for (const char* key : {"position","target"}) patch[key][0]=patch[key][0].get<float>()+1;
    ProjectorCommand("add_projector",{{"patch",patch}});
}

#ifdef LE_BUI
void BuildNativeProjectors(BKNode* parent)
{
    if (!SupportsProjectors())
    {
        nativeUi_.Label(parent,"Use an ordinary resident level for projected lights.");
        return;
    }
    auto* body = nativeUi_.Section(parent,"Projected lights",true);
    nativeUi_.Button(body,"View from player spawn",[this]{ViewTestStart("default");});
    auto rows = document_.value("projectors",Json::array());
    auto id = CurrentProjector();
    auto* actions = nativeUi_.Row(body);
    nativeUi_.Button(actions,"Add light",[this]{ ProjectorCommand("add_projector",Json::object()); },
                     [this]{ return document_.value("projectors",Json::array()).size()<4; });
    if (rows.empty())
    {
        nativeUi_.Label(body,"Cast a window or a soft pool onto a floor. Up to four per level.");
        return;
    }
    nativeUi_.Button(actions,"Duplicate",[this,id]{ CopyProjector(id); },
                     [this]{ return document_.value("projectors",Json::array()).size()<4; });
    nativeUi_.Button(actions,"Remove",[this,id]{ ProjectorCommand("delete_projector",{{"id",id}}); });
    std::vector<std::pair<std::string,std::string>> lights, patterns{
        {"rose","Rose window"},{"lattice","Lattice"},{"clear","Soft pool"}};
    for (const auto& entry : rows)
    {
        std::string key=entry.at("id");
        lights.emplace_back(key,key);
    }
    nativeUi_.Choice(body,"Light",lights,[this]{ return CurrentProjector(); },
        [this](const std::string& key){ projectorHandle_.reset(); activeProjector_=key; });
    for (const auto& material : ResolvedDefinitions("materials"))
        if (material.contains("texture"))
        {
            std::string key=material.at("id");
            patterns.emplace_back("material/"+key,"Texture / "+key);
        }
    nativeUi_.Choice(body,"Pattern",patterns,[this,id]{
        auto light=Projector(id);
        return light.contains("texture") ? "material/"+light.value("texture","") : light.value("pattern","rose");
    },[this,id](const std::string& value){
        if (value.starts_with("material/")) SetProjector(id,{{"pattern","material"},{"texture",value.substr(9)}});
        else SetProjector(id,{{"pattern",value}});
    });
    nativeUi_.Toggle(body,"Show footprint guides",[this]{return projectorGuides_;},
                     [this](bool enabled){projectorGuides_=enabled; if (!enabled) projectorHandle_.reset();});
    auto* handles = nativeUi_.Row(body);
    for (const std::string field : {"position","target"})
    {
        nativeUi_.Button(handles,field=="position" ? "Move source" : "Move target",
                         [this,id,field]{SelectProjector(id,field);});
        nativeUi_.Vec3(body,field=="position" ? "Source (m)" : "Floor target (m)",
            [this,id,field]{return NativeAuthorVector(Projector(id).at(field));},
            [this,id,field](std::array<double,3> xyz){SetProjector(id,{{field,xyz}});},.05);
    }
    nativeUi_.Label(body,"Set target Y to the floor height. Size is measured on that plane.");
    auto number = [this,id](BKNode* panel,std::string key,std::string label,double low,double high){
        nativeUi_.Number(panel,label,[this,id,key]{
            auto light=Projector(id);
            return light.value(key,light.value("intensity",1.));
        },[this,id,key](double value){SetProjector(id,{{key,value}});},low,high,.05,2);
    };
    number(body,"width","Width (m)",.25,32);
    number(body,"height","Length (m)",.25,32);
    NativeAuthorRgb(body,"Glass tint",[this,id]{return NativeAuthorColor(Projector(id).at("color"));},
        [this,id](std::array<float,4> rgb){SetProjector(id,{{"color",{rgb[0],rgb[1],rgb[2]}}});});
    number(body,"intensity","Intensity",0,4);
    nativeUi_.Toggle(body,"Change when door opens",[this,id]{return Projector(id).contains("open_intensity");},
        [this,id](bool enabled){
            SetProjector(id,{{"open_intensity",enabled ? Projector(id).at("intensity") : Json(nullptr)}});
        });
    if (Projector(id).contains("open_intensity"))
        number(body,"open_intensity","Door open",0,4);
    nativeUi_.Toggle(body,"Preview door open",[this]{return projectorOpen_;},
                     [this](bool enabled){projectorOpen_=enabled;});
    auto* effects = nativeUi_.Section(body,"ROM atmosphere and shadows",true);
    number(effects,"shaft","Light shaft",0,1);
    number(effects,"dust","Dust",0,1);
    number(effects,"shadow","Guard shadow",0,1);
    number(effects,"softness","Softness",0,1);
    nativeUi_.Label(body,"Spotlight preview. Check beam and shadows in the ROM.");
    nativeUi_.Label(body,"Visual only. Use gameplay lights to change detection.");
}
#else
void DrawProjectorControls()
{
    if (!SupportsProjectors() || !ImGui::CollapsingHeader("Projected lights")) return;
    auto rows=document_.value("projectors",Json::array());
    if (rows.size()<4 && ImGui::Button("Add projected light")) ProjectorCommand("add_projector",Json::object());
    ImGui::Checkbox("Show footprint guides",&projectorGuides_);
    ImGui::Checkbox("Preview door open",&projectorOpen_);
    for (const auto& row : rows)
    {
        std::string id=row.at("id");
        if (!ImGui::TreeNode(id.c_str())) continue;
        auto light=Projector(id);
        if (ImGui::BeginCombo("Pattern",light.value("texture",light.value("pattern","rose")).c_str()))
        {
            for (const char* pattern : {"rose","lattice","clear"})
                if (ImGui::Selectable(pattern)) SetProjector(id,{{"pattern",pattern}});
            for (const auto& mat : ResolvedDefinitions("materials"))
                if (mat.contains("texture") && ImGui::Selectable(mat.at("id").get<std::string>().c_str()))
                    SetProjector(id,{{"pattern","material"},{"texture",mat.at("id")}});
            ImGui::EndCombo();
        }
        for (const std::string key : {"position","target","color"})
        {
            auto v = Vector(light.at(key));
            if (key=="color" ? ImGui::ColorEdit3("Tint",&v.x) : ImGui::DragFloat3(key.c_str(),&v.x,.05f))
                SetProjector(id,{{key,{v.x,v.y,v.z}}});
        }
        for (const std::string key : {"width","height","intensity","open_intensity","shaft","dust","shadow","softness"})
        {
            float v=light.value(key,light.value("intensity",1.f));
            bool size=key=="width" || key=="height";
            if (ImGui::DragFloat(key.c_str(),&v,.02f,size?.25f:0,size?32:key.ends_with("intensity")?4:1))
                SetProjector(id,{{key,v}});
        }
        if (light.contains("open_intensity") && ImGui::Button("Link door brightness"))
            SetProjector(id,{{"open_intensity",nullptr}});
        if (ImGui::Button("Remove light")) ProjectorCommand("delete_projector",{{"id",id}});
        ImGui::TreePop();
    }
}
#endif
