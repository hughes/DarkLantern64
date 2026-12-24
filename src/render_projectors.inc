/* Ordinary Tiny3D rooms. The same field lights posed vertices and the
 * floor. The opaque scene owns depth. Every effect buffer is tied to the
 * model frame slot and may be rewritten only after that slot's fence. */
#include "meridian_penumbra.h"

enum { GLASS_RAYS=5, GLASS_GRAINS=12, GLASS_GRID=6, GLASS_STRIP=12 };
typedef struct {
    T3DMat4FP matrix,floor_projection;
    T3DVertPacked pool[GLASS_GRID*GLASS_GRID/2];
    T3DVertPacked rays[GLASS_RAYS*GLASS_STRIP/2];
    T3DVertPacked grains[GLASS_GRAINS*5/2];
    T3DVertPacked shadows[]; /* four corners per occupied joint */
} ProjectorBuffer;

typedef struct { DlVec3 foot,color; float width; } ProjectorRay;
typedef struct {
    DlProjectorBasis basis;
    ProjectorBuffer *slot[GPU_FRAMES],*buffer;
    ProjectorRay rays[GLASS_RAYS];
    float units,power,fade;
    unsigned shadows;
    bool floor_visible,beam_visible;
} ProjectorPass;

static ProjectorPass projectors[DL_MAX_PROJECTORS];
static int projector_count;
static DlProjectorLimb *projector_limbs[MAX_MODELS];
static uint8_t projector_penumbra[32*32] __attribute__((aligned(16)));
static uint8_t projector_clear[32*32] __attribute__((aligned(16)));

static void projector_release(void){
    for(int i=0;i<projector_count;++i)
        for(unsigned f=0;f<GPU_FRAMES;++f)free(projectors[i].slot[f]);
    projector_count=0;
    for(int i=0;i<MAX_MODELS;++i){
        free(projector_limbs[i]);
        projector_limbs[i]=NULL;
    }
}

static float projector_brightness(DlVec3 c){
    return fmaxf(c.x,fmaxf(c.y,c.z));
}

static void projector_rays_prepare(ProjectorPass *pass){
    const DlProjector *p=pass->basis.light;
    /* Start in five different bands. Look a short distance around each
     * point for a transmissive pane, avoiding dark leadwork. */
    static const DlVec2 centers[GLASS_RAYS]={{.5f,.5f},{.22f,.54f},{.78f,.50f},{.46f,.22f},{.61f,.80f}};
    for(int k=0;k<GLASS_RAYS;++k){
        ProjectorRay *ray=pass->rays+k;
        float best=-1;
        for(int y=-1;y<=1;++y)for(int x=-1;x<=1;++x){
            float u=centers[k].u+x*.072f,v=centers[k].v+y*.072f;
            DlVec3 color=dl_projector_sample(&pass->basis,u,v);
            float score=color.x+color.y+color.z-.05f*(x*x+y*y);
            if(score>best){
                ray->color=color;
                ray->foot=dl_projector_point(&pass->basis,u,v,0);
                best=score;
            }
        }
        ray->width=fminf(p->width,p->height)*(k?.135f:.34f);
    }
}

static size_t projector_prepare(const DlLevel *level){
    projector_release();
    assertf(level->projector_count>=0&&level->projector_count<=DL_MAX_PROJECTORS,"Invalid projector count");
    projector_count=level->projector_count;
    if(!projector_count)return 0;
    size_t bytes=0;
    for(unsigned y=0;y<32;++y)for(unsigned x=0;x<32;++x){
        projector_penumbra[32*y+x]=moon_soft_texel(x,y);
        const DlProjector clear={0};
        unsigned intensity=(unsigned)(.5f+15*dl_projector_edge(&clear,x/31.f,y/31.f));
        projector_clear[32*y+x]=(intensity<<4)|0x0fu;
    }
    data_cache_hit_writeback(projector_penumbra,sizeof projector_penumbra);
    data_cache_hit_writeback(projector_clear,sizeof projector_clear);
    unsigned bones=0;
    for(int i=0;i<level->model_count;++i){
        const DlModelInstance *instance=level->models+i;
        const DlMesh *mesh=level->meshes+instance->mesh;
        if(instance->role!=DL_MODEL_GUARD||!mesh->animation)continue;
        size_t size=mesh->animation->bone_count*sizeof(DlProjectorLimb);
        projector_limbs[i]=malloc(size);
        assertf(projector_limbs[i],"Cannot allocate shadow casters");
        dl_projector_limbs(mesh,projector_limbs[i]);
        bytes+=size;
        bones+=mesh->animation->bone_count;
    }
    for(int i=0;i<projector_count;++i){
        ProjectorPass *pass=projectors+i;
        const DlProjector *p=level->projectors+i;
        pass->basis=dl_projector_basis(p);
        /* Pack relative to the pool so distant rooms retain precision. */
        DlVec3 rise=pass->basis.rise;
        float extent=fmaxf(rise.y,fmaxf(fabsf(rise.x),fabsf(rise.z)))+p->width+p->height+2;
        pass->units=1024;
        while(pass->units*extent>32760)pass->units*=.5f;
        projector_rays_prepare(pass);
        size_t size=sizeof(ProjectorBuffer)+(p->shadow>0?bones*2*sizeof(T3DVertPacked):0);
        for(int f=0;f<GPU_FRAMES;++f){
            pass->slot[f]=memalign(16,size);
            assertf(pass->slot[f],"Cannot allocate projector geometry");
            memset(pass->slot[f],0,size);
            bytes+=size;
        }
    }
    debugf("DL64 projectors count=%d caster_bones=%u bytes=%lu\n",projector_count,bones,(unsigned long)bytes);
    return bytes;
}

static DlVec3 projector_camera(const Camera *camera,DlVec3 point){
    DlVec3 v=sub(point,camera->eye);
    return (DlVec3){dot(v,camera->right),dot(v,camera->up),dot(v,camera->forward)};
}

static void projector_begin(const DlGame *g,const Camera *camera,unsigned frame){
    for(int i=0;i<projector_count;++i){
        ProjectorPass *pass=projectors+i;
        const DlProjector *p=pass->basis.light;
        pass->buffer=pass->slot[frame];
        pass->shadows=0;
        pass->power=g->door_open?p->open_intensity:p->intensity;
        DlVec3 center=projector_camera(camera,p->target);
        DlVec3 mid=projector_camera(camera,add(p->target,mul(pass->basis.rise,.5f)));
        float r=.5f*sqrtf(p->width*p->width+p->height*p->height);
        pass->floor_visible=pass->power>0&&camera->eye.y>p->target.y&&dl_render_sphere_visible(&frustum,center,r);
        pass->beam_visible=pass->power>0&&(p->shaft>0||p->dust>0)&&
            dl_render_sphere_visible(&frustum,mid,r+.5f*sqrtf(dot(pass->basis.rise,pass->basis.rise)));
        const DlEnvironment *env=&g->level->environment;
        pass->fade=env->enabled?clampf((env->fog_far-center.z)/(env->fog_far-env->fog_near),0,1):1;
    }
}

static inline uint32_t projector_color(DlVec3 c,float alpha){
    return ((uint32_t)clampf(c.x*255,0,255)<<24)|((uint32_t)clampf(c.y*255,0,255)<<16)|
           ((uint32_t)clampf(c.z*255,0,255)<<8)|(uint32_t)clampf(alpha,0,255);
}

static inline void projector_vertex(const ProjectorPass *pass,T3DVertPacked *pairs,unsigned n,
                                    DlVec3 world,uint32_t color,int s,int t){
    T3DVertPacked *q=pairs+n/2;
    int16_t *xyz=n&1?q->posB:q->posA,*st=n&1?q->stB:q->stA;
    DlVec3 p=mul(sub(world,pass->basis.light->target),pass->units);
    xyz[0]=(int16_t)p.x;xyz[1]=(int16_t)p.y;xyz[2]=(int16_t)p.z;
    st[0]=s;st[1]=t;
    if(n&1)q->rgbaB=color;else q->rgbaA=color;
}

static float projector_transmission(const ProjectorPass *pass,DlVec2 uv){
    return projector_brightness(dl_projector_sample(&pass->basis,uv.u,uv.v));
}

static void projector_shadow(ProjectorPass *pass,const DlProjectorLimb *limb,float scale,
                             const DlAnimMatrix *joint){
    const DlProjector *p=pass->basis.light;
    DlVec3 a=dl_render_matrix_point(joint,limb->a),b=dl_render_matrix_point(joint,limb->b);
    float ha=a.y-p->target.y,hb=b.y-p->target.y;
    DlVec2 u=dl_projector_uv(&pass->basis,a),v=dl_projector_uv(&pass->basis,b);
    if(!dl_projector_clip(&u,&v,&ha,&hb,pass->basis.rise.y))return;
    float mid=projector_transmission(pass,(DlVec2){(u.u+v.u)*.5f,(u.v+v.v)*.5f});
    float alpha0=projector_transmission(pass,u),alpha1=projector_transmission(pass,v);
    if(alpha0+alpha1+mid<.025f)return;
    float gain=105*p->shadow*fminf(1,pass->power)*pass->fade;
    unsigned start=moon_soft_opacity((unsigned)(gain*(alpha0+mid)),ha);
    unsigned end=moon_soft_opacity((unsigned)(gain*(alpha1+mid)),hb);
    if(!(start|end))return;
    a=dl_projector_point(&pass->basis,u.u,u.v,0);
    b=dl_projector_point(&pass->basis,v.u,v.v,0);
    float softness=2*p->softness,limit=.5f*fminf(p->width,p->height);
    float ra=fminf(limit,moon_soft_radius(limb->radius*scale,ha*softness));
    float rb=fminf(limit,moon_soft_radius(limb->radius*scale,hb*softness));
    DlVec3 axis=sub(b,a);
    float length=sqrtf(dot(axis,axis));
    axis=length>.0001f?mul(axis,1/length):(DlVec3){pass->basis.fx,0,pass->basis.fz};
    DlVec3 side={-axis.z,0,axis.x};
    a=sub(a,mul(axis,ra));b=add(b,mul(axis,rb));
    /* A stable band per bind-pose joint prevents switching mask cells
     * on a moving foot. Spread and opacity still follow the posed height. */
    float rest=(limb->a.y+limb->b.y)*.5f*scale;
    unsigned band=(unsigned)clampf(rest*softness*2+.4f,0,3);
    int s=(band&1)*512,t=(band>>1)*512;
    uint32_t tint=0x382d8400u;
    T3DVertPacked *out=pass->buffer->shadows+2*pass->shadows++;
    projector_vertex(pass,out,0,sub(a,mul(side,ra)),tint|start,s,t);
    projector_vertex(pass,out,1,add(a,mul(side,ra)),tint|start,s+480,t);
    projector_vertex(pass,out,2,add(b,mul(side,rb)),tint|end,s+480,t+480);
    projector_vertex(pass,out,3,sub(b,mul(side,rb)),tint|end,s,t+480);
}

static inline uint32_t projector_lit(uint32_t base,const uint8_t *lift){
    /* Preserve the fog alpha and clamp each color independently. */
    unsigned r=(base>>24)+lift[0],g=((base>>16)&255)+lift[1],b=((base>>8)&255)+lift[2];
    return ((r>255?255:r)<<24)|((g>255?255:g)<<16)|((b>255?255:b)<<8)|(base&255);
}

static void projector_paint(const ProjectorPass *pass,const DlMesh *mesh,const DlModelInstance *instance,
                            GpuModel *model,unsigned frame){
    /* The original upload finished consuming depth scratch. Reuse four
     * bytes per source vertex, then scatter through the existing seam map. */
    const DlProjectorBasis *basis=&pass->basis;
    const DlProjector *p=basis->light;
    uint8_t *lift=(uint8_t *)gpu_vertex_fog;
    DlVec3 incoming[DL_ANIMATION_MAX_BONES];
    if(mesh->normals){
        float gain=(1.f/127)/sqrtf(dot(basis->rise,basis->rise));
        DlVec3 sun=mul(basis->rise,gain);
        for(unsigned b=0;b<mesh->animation->bone_count;++b){
            const float *m=gpu_world_palette[b].m;
            DlAnimMatrix normal;
            if(instance->scale.x!=1||instance->scale.y!=1||instance->scale.z!=1){
                const ModelPose *pose=&model->transform.pose;
                dl_render_normal_matrix(&normal,instance->scale,pose->sine,pose->cosine,false,&animation_skin[b]);
                m=normal.m;
            }
            incoming[b]=(DlVec3){sun.x*m[0]+sun.y*m[4]+sun.z*m[8],sun.x*m[1]+sun.y*m[5]+sun.z*m[9],
                                  sun.x*m[2]+sun.y*m[6]+sun.z*m[10]};
        }
    }
    bool any=false;
    for(int i=0;i<mesh->vertex_count;++i){
        const unsigned bone=mesh->animation->vertex_bones[i];
        uint8_t *shade=lift+4*i;
        shade[0]=shade[1]=shade[2]=0;
        DlProjectorTap tap={0};
#ifdef DL_RENDER_HYBRID
        /* The same skinned position can appear on either side of a UV
         * or normal seam. Share the glass sample, but shade each normal. */
        int source=model->mesh->representatives?model->mesh->representatives[i]:i;
        if(source!=i)tap=gpu_colors.taps[source];
        else
#endif
        {
            DlVec3 world=dl_render_matrix_point(&gpu_world_palette[bone],mesh->vertices[i]);
            if(world.y>=p->target.y&&world.y<=p->position.y){
                DlVec2 uv=dl_projector_uv(basis,world);
                tap=dl_projector_tap(basis,uv.u,uv.v);
            }
        }
#ifdef DL_RENDER_HYBRID
        gpu_colors.taps[i]=tap;
#endif
        if(!tap.rgb)continue;
        DlVec3 light=dl_projector_tint(p->color,tap);
        float power=150*pass->power;
        if(mesh->normals){
            DlNormal n=mesh->normals[i];
            float cosine=dot(incoming[bone],(DlVec3){n.x,n.y,n.z});
            power*=clampf(.38f+.62f*cosine,.12f,1);
        }
        shade[0]=(uint8_t)clampf(light.x*power,0,255);
        shade[1]=(uint8_t)clampf(light.y*power,0,255);
        shade[2]=(uint8_t)clampf(light.z*power,0,255);
        any|=(shade[0]|shade[1]|shade[2])!=0;
    }
    if(!any)return;
    const DlRenderBatches *batches=&model->mesh->batches;
    for(unsigned side=0;side<1u+instance->double_sided;++side){
        T3DVertPacked *out=model->vertices[frame][side];
        for(unsigned j=0;j<batches->vertex_count/2;++j){
            unsigned a=batches->vertices[2*j].source_vertex,b=batches->vertices[2*j+1].source_vertex;
            out[j].rgbaA=projector_lit(out[j].rgbaA,lift+4*a);
            out[j].rgbaB=projector_lit(out[j].rgbaB,lift+4*b);
        }
        data_cache_hit_writeback(out,batches->vertex_count/2*sizeof *out);
    }
}

/* A guard outside the view can still cast a visible shadow. Reconstruct
 * that pose only when the floor and its possible occluder overlap. */
static bool projector_actor(const DlGame *g,int index,unsigned frame,bool visible){
    const DlProjectorLimb *limbs=projector_limbs[index];
    if(!limbs)return false;
    const DlModelInstance *instance=g->level->models+index;
    const DlMesh *mesh=g->level->meshes+instance->mesh;
    const ModelCache *cache=models+index;
    GpuModel *model=gpu_models[index];
    bool ready=visible;
    for(int i=0;i<projector_count;++i){
        ProjectorPass *pass=projectors+i;
        if(pass->power<=0)continue;
        bool shadow=pass->floor_visible&&pass->basis.light->shadow>0;
        if(!visible&&!shadow)continue;
        if(!dl_projector_intersects(&pass->basis,cache->bounds_center,cache->bounds_radius))continue;
        if(!ready){
            if(!dl_game_model_visible(g,instance))return false;
            DlProfileMark mark=dl_profile_mark();
            sample_model_animation(g,index);
            uint32_t ticks=animation_elapsed_ticks(mark);
            animation_sample_ticks+=ticks;
            if(ticks>animation_sample_max)animation_sample_max=ticks;
            ++animation_poses;
            for(unsigned b=0;b<mesh->animation->bone_count;++b)
                dl_render_affine_compose(&gpu_world_palette[b],&model->transform.world,&animation_skin[b]);
            ready=true;
        }
        if(visible)projector_paint(pass,mesh,instance,model,frame);
        if(shadow){
            DlVec3 s=instance->scale;
            float scale=fmaxf(fabsf(s.x),fmaxf(fabsf(s.y),fabsf(s.z)));
            for(unsigned b=0;b<mesh->animation->bone_count;++b)if(limbs[b].radius>0)
                projector_shadow(pass,limbs+b,scale,&gpu_world_palette[b]);
        }
    }
    return ready;
}

static void projector_matrix(ProjectorPass *pass,const Camera *camera){
    DlVec3 origin=pass->basis.light->target;
    DlAnimMatrix world={.m={1,0,0,origin.x,0,1,0,origin.y,0,0,1,origin.z}},view;
    DlCameraBasis basis={camera->right,camera->up,camera->forward};
    T3DMat4 m;
    dl_render_modelview(&view,&world,camera->eye,basis,gpu_units,pass->units);
    dl_render_matrix_column_major(m.m,&view);
    t3d_mat4_to_fixed(&pass->buffer->matrix,&m);
    data_cache_hit_writeback(&pass->buffer->matrix,sizeof pass->buffer->matrix);
    t3d_matrix_set(&pass->buffer->matrix,false);
}

static void projector_load(T3DVertPacked *vertices,unsigned count){
    count=(count+1)&~1u;
    data_cache_hit_writeback(vertices,count/2*sizeof *vertices);
    t3d_vert_load(vertices,0,count);
}

/* Change only clip Z. A world-space lift moves the pattern and loses its
 * depth advantage with distance. W = -viewZ, so increasing this coefficient
 * subtracts a constant from Z/W without moving the gel in screen space. */
static void projector_floor_projection(ProjectorPass *pass,const Camera *camera,const T3DViewport *viewport){
    T3DMat4 projection=viewport->matProj;
    float height=camera->eye.y-pass->basis.light->target.y;
    float pixels=focal*(FRAME_BOTTOM-FRAME_TOP)/(VIEW_BOTTOM-VIEW_TOP);
    projection.m[2][2]+=dl_projector_depth_bias(-projection.m[3][2]/gpu_units,pixels,height);
    T3DMat4FP *out=&pass->buffer->floor_projection;
    t3d_mat4_to_fixed(out,&projection);
    data_cache_hit_writeback(out,sizeof *out);
    t3d_matrix_set_proj(out);
}

static void projector_pool(const ProjectorPass *pass){
    T3DVertPacked *out=pass->buffer->pool;
    const DlProjector *p=pass->basis.light;
    /* An inset grid ring feathers the edge of rectangular window panes.
     * The clear-beam texture already contains radial intensity. */
    static const float positions[GLASS_GRID]={0,.125f,.375f,.625f,.875f,1};
    float gain=dl_projector_floor_gain(pass->power,pass->fade);
    for(int y=0;y<GLASS_GRID;++y)for(int x=0;x<GLASS_GRID;++x){
        float u=positions[x],v=positions[y];
        DlVec3 pt=dl_projector_point(&pass->basis,u,v,0);
        float alpha=p->transmission?gain*dl_projector_edge(p,u,v):gain;
        projector_vertex(pass,out,y*GLASS_GRID+x,pt,projector_color(p->color,alpha),
                         (int)(u*31*32),(int)(v*31*32));
    }
    surface_t tex=p->transmission?surface_make_linear((void*)p->transmission,FMT_RGBA16,32,32):
                                  surface_make_linear(projector_clear,FMT_IA8,32,32);
    rdpq_tex_upload(TILE0,&tex,NULL);
    ++texture_uploads;
    projector_load(out,GLASS_GRID*GLASS_GRID);
    for(int j=0;j<GLASS_GRID-1;++j)for(int i=0;i<GLASS_GRID-1;++i){
        int a=j*GLASS_GRID+i,b=a+GLASS_GRID;
        t3d_tri_draw(a,b,b+1);
        t3d_tri_draw(a,b+1,a+1);
    }
    submitted_triangles+=2*(GLASS_GRID-1)*(GLASS_GRID-1);
    t3d_tri_sync();
}

static void projector_draw_shadows(const ProjectorPass *pass){
    if(!pass->shadows)return;
    /* Only the light adds. Keep the soft shadow mask in texture alpha. */
    rdpq_mode_push();
    rdpq_mode_blender(RDPQ_BLENDER_MULTIPLY);
    rdpq_mode_combiner(RDPQ_COMBINER_TEX_SHADE);
    rdpq_change_other_modes_raw(SOM_COVERAGE_DEST_MASK,SOM_COVERAGE_DEST_SAVE);
    surface_t tex=surface_make_linear(projector_penumbra,FMT_IA8,32,32);
    rdpq_tex_upload(TILE0,&tex,NULL);
    ++texture_uploads;
    for(unsigned base=0;base<pass->shadows;base+=16){
        unsigned count=pass->shadows-base;
        if(count>16)count=16;
        projector_load(pass->buffer->shadows+base*2,count*4);
        for(unsigned i=0;i<count*4;i+=4){
            t3d_tri_draw(i,i+1,i+2);
            t3d_tri_draw(i,i+2,i+3);
        }
        submitted_triangles+=count*2;
        t3d_tri_sync();
    }
    rdpq_mode_pop();
}

static void projector_rays(const ProjectorPass *pass,const Camera *camera){
    const DlProjector *p=pass->basis.light;
    if(p->shaft<=0)return;
    static const float heights[4]={0,.18f,.78f,1};
    static const float envelope[4]={0,.58f,1,.12f};
    T3DVertPacked *out=pass->buffer->rays;
    unsigned n=0;
    for(int i=0;i<GLASS_RAYS;++i){
        const ProjectorRay *ray=pass->rays+i;
        float gain=pass->power*p->shaft*(i?89:58);
        if(gain*projector_brightness(ray->color)<1)continue;
        DlVec3 side=cross(pass->basis.rise,sub(camera->eye,ray->foot));
        side=mul(side,ray->width/sqrtf(dot(side,side)+.001f));
        uint32_t tint=projector_color(ray->color,0);
        for(int j=0;j<4;++j){
            DlVec3 center=add(ray->foot,mul(pass->basis.rise,heights[j]));
            DlVec3 offset=mul(side,1-.21f*heights[j]);
            uint32_t highlight=tint|(unsigned)clampf(gain*envelope[j],0,255);
            projector_vertex(pass,out,n++,sub(center,offset),tint,0,0);
            projector_vertex(pass,out,n++,center,highlight,0,0);
            projector_vertex(pass,out,n++,add(center,offset),tint,0,0);
        }
    }
    if(!n)return;
    projector_load(out,n);
    for(unsigned k=0;k<n;k+=GLASS_STRIP)for(unsigned j=k;j<k+9;j+=3){
        t3d_tri_draw(j,j+1,j+4);
        t3d_tri_draw(j,j+4,j+3);
        t3d_tri_draw(j+1,j+2,j+5);
        t3d_tri_draw(j+1,j+5,j+4);
    }
    submitted_triangles+=n;
    t3d_tri_sync();
}

static void projector_dust(const ProjectorPass *pass,const Camera *camera,float elapsed){
    const DlProjector *p=pass->basis.light;
    if(p->dust<=0)return;
    T3DVertPacked *out=pass->buffer->grains;
    unsigned n=0;
    /* Stable world paths. Only the billboard axes follow the eye. Vary the
     * speed per mote and dissolve at both ends before wrapping. */
    for(int i=0;i<GLASS_GRAINS;++i){
        float t=elapsed*(.048f+.006f*((i*5)%7))+i*.38197f;
        float h=1-(t-floorf(t));
        float u=.16f+.68f*((i*7)%13)/12.f+.074f*sinf(t*5+i);
        float v=.15f+.7f*((i*3)%11)/10.f+.061f*cosf(t*7+i);
        DlVec3 point=dl_projector_point(&pass->basis,u,v,h);
        DlVec3 c=projector_camera(camera,point);
        if(c.z<.28f||!dl_render_sphere_visible(&frustum,c,.2f))continue;
        DlVec3 color=dl_projector_sample(&pass->basis,u,v);
        float gain=p->dust*pass->power*4*h*(1-h)*clampf(1-c.z/30,0,1);
        float alpha=370*gain*projector_brightness(color);
        if(alpha<6)continue;
        color=add(mul(color,.72f),(DlVec3){.28f,.28f,.28f});
        uint32_t bright=projector_color(color,alpha),edge=bright&~255u;
        float r=.012f+c.z*.0055f;
        DlVec3 right=mul(camera->right,r),up=mul(camera->up,r*1.12f);
        projector_vertex(pass,out,n++,point,bright,0,0);
        projector_vertex(pass,out,n++,sub(point,right),edge,0,0);
        projector_vertex(pass,out,n++,add(point,up),edge,0,0);
        projector_vertex(pass,out,n++,add(point,right),edge,0,0);
        projector_vertex(pass,out,n++,sub(point,up),edge,0,0);
    }
    if(!n)return;
    projector_load(out,n);
    for(unsigned i=0;i<n;i+=5){
        t3d_tri_draw(i,i+1,i+2);
        t3d_tri_draw(i,i+2,i+3);
        t3d_tri_draw(i,i+3,i+4);
        t3d_tri_draw(i,i+4,i+1);
    }
    submitted_triangles+=n/5*4;
    t3d_tri_sync();
}

static void projector_draw(const Camera *camera,float elapsed){
    if(!projector_count)return;
    t3d_tri_sync();
    rdpq_mode_fog(0);
    rdpq_mode_tlut(TLUT_NONE);
    rdpq_mode_antialias(AA_NONE);
    rdpq_mode_zbuf(true,false);
    rdpq_mode_blender(RDPQ_BLENDER_MULTIPLY);
    rdpq_mode_filter(FILTER_BILINEAR);
    rdpq_mode_push();
    /* Opaque leading is black in the transmission map. Filter it once
     * in RGB. Multiplying by filtered texture alpha again squares the
     * transmission at pane edges. Leave all existing floor light intact. */
    rdpq_mode_blender(RDPQ_BLENDER_ADDITIVE);
    rdpq_mode_combiner(RDPQ_COMBINER1((TEX0,0,SHADE,0),(0,0,0,SHADE)));
    rdpq_change_other_modes_raw(SOM_COVERAGE_DEST_MASK,SOM_COVERAGE_DEST_SAVE);
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_DEPTH|T3D_FLAG_TEXTURED);
    const T3DViewport *viewport=t3d_viewport_get();
    const DlProjector *receiver=NULL;
    for(int i=0;i<projector_count;++i){
        ProjectorPass *pass=projectors+i;
        if(!pass->floor_visible||pass->fade<=0)continue;
        if(!receiver||receiver->target.y!=pass->basis.light->target.y){
            projector_floor_projection(pass,camera,viewport);
            receiver=pass->basis.light;
        }
        projector_matrix(pass,camera);
        projector_pool(pass);
        projector_draw_shadows(pass);
    }
    /* Shafts and dust use the ordinary scene projection and coverage. */
    if(receiver)t3d_matrix_set_proj(&viewport->_matProjFP);
    rdpq_mode_pop();
    rdpq_mode_combiner(RDPQ_COMBINER_SHADE);
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_DEPTH);
    for(int i=0;i<projector_count;++i){
        ProjectorPass *pass=projectors+i;
        if(!pass->beam_visible)continue;
        if(!pass->floor_visible||pass->fade<=0)projector_matrix(pass,camera);
        else t3d_matrix_set(&pass->buffer->matrix,false);
        projector_rays(pass,camera);
        projector_dust(pass,camera,elapsed);
    }
}
