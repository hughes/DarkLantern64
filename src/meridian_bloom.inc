/* Small, depth-tested light sprites. One immutable 1 KiB falloff texture
 * covers soft discs, hot cores, long glints and the mica in the shafts.
 * Frame-fenced vertices carry color, shape and brightness. */
enum { GLOW_MAX=72, GLOW_BATCH=16 };
typedef struct {
    T3DVertPacked quads[GLOW_MAX*2];
} GlowBuffer;
static GlowBuffer *glow_buffers;
static uint8_t glow_mask[DL_GLOW_SIZE*DL_GLOW_SIZE] __attribute__((aligned(16)));
static unsigned glow_count,glow_effects;
static GlowBuffer *glow_buffer;
static const Camera *glow_camera;
#ifdef DL_MERIDIAN_HYBRID
static rspq_block_t *glow_quads[GLOW_BATCH+1],*glow_upload;
#endif

static void glow_prepare(void){
    glow_buffers=memalign(16,GPU_FRAMES*sizeof *glow_buffers);
    assertf(glow_buffers,"Cannot allocate bloom frame buffers");
    memset(glow_buffers,0,GPU_FRAMES*sizeof *glow_buffers);
    for(int f=0;f<GPU_FRAMES;++f)for(int i=0;i<GLOW_MAX;++i){
        T3DVertPacked *q=glow_buffers[f].quads+2*i;
        q[0].stB[0]=q[1].stA[0]=q[0].stA[1]=q[0].stB[1]=31*32;
    }
    for(int y=0;y<DL_GLOW_SIZE;++y)for(int x=0;x<DL_GLOW_SIZE;++x)
        glow_mask[y*DL_GLOW_SIZE+x]=dl_bloom_texel(x,y);
    data_cache_hit_writeback(glow_mask,sizeof glow_mask);
#ifdef DL_MERIDIAN_HYBRID
    /* Only the quad count, colors and positions vary. Both the mask and
     * winding are fixed, including a partial batch at the end of a draw. */
    surface_t mask=surface_make_linear(glow_mask,FMT_I8,DL_GLOW_SIZE,DL_GLOW_SIZE);
    rspq_block_begin();
    rdpq_tex_upload(TILE0,&mask,NULL);
    glow_upload=rspq_block_end();
    for(unsigned count=1;count<=GLOW_BATCH;++count){
        rspq_block_begin();
        DlEffectFaces glow_faces={0};
        for(unsigned v=0;v<4*count;v+=4){
            effect_face(&glow_faces,v,v+1,v+2);
            effect_face(&glow_faces,v,v+2,v+3);
        }
        effect_sync(&glow_faces);
        glow_quads[count]=rspq_block_end();
    }
#endif
}

/* Concentric sprites share their projection and depth bias. Keep the
 * original (unbiased) coordinates for the visibility test of each layer. */
typedef struct { DlVec3 point; float x,y,z,depth; } GlowSource;

static inline bool glow_project(GlowSource *s,DlVec3 p,float w,float h,float bias){
    const Camera *c=glow_camera;
    DlVec3 rel=sub(p,c->eye);
    float z=dot(rel,c->forward);
    if(z<.21f)return false;
    s->x=fabsf(dot(rel,c->right));
    if(s->x>z+w)return false;
    s->y=fabsf(dot(rel,c->up));
    if(s->y>.51f*z+h)return false;
    s->z=z;
    if(bias>0){
        float push=bias<.34f*z?bias:.34f*z;
        p=sub(p,mul(rel,push/sqrtf(dot(rel,rel))));
        z-=push;
    }
    s->point=p;
    s->depth=z;
    return true;
}

__attribute__((noinline))
static void glow_layer(unsigned effect,const GlowSource *s,float w,float h,uint32_t rgb,float opacity){
    if(opacity<1||glow_count>=GLOW_MAX)return;
    const Camera *c=glow_camera;
    DlVec3 p=s->point;
    DlVec3 dx,dy;
    if(effect==DL_GLOW_GLASS){
        dx=(DlVec3){w,0,0};dy=(DlVec3){0,h,0};
    }else{
        float z=s->depth;
        opacity*=clampf((z-.16f)*3,0,1);
        float cap=effect==DL_GLOW_SUN?.52f:.34f;
        float limit=cap*z,size=w>h?w:h;
        float scale=limit<size?limit/size:1;
        dx=(DlVec3){c->right.x*(scale*w),0,c->right.z*(scale*w)};dy=mul(c->up,scale*h);
    }
    if(opacity<1)return;
    uint32_t color=rgb|(uint32_t)clampf(opacity,0,255);
    T3DVertPacked *pairs=glow_buffer->quads+glow_count*2;
    ++glow_count;
    glow_effects|=effect;
    /* Horizontal billboard axes, including the glass, have zero Y.
     * Keep the prior bottom/top then left/right evaluation order. */
    DlVec3 bottom=sub(p,dy),top=add(p,dy);
    moon_vertex(pairs,0,sub(bottom,dx),color);
    moon_vertex(pairs,2,add(top,dx),color);
    pairs[0].posB[0]=(int16_t)((bottom.x+dx.x)*MOON_SCALE);
    pairs[0].posB[1]=pairs[0].posA[1];
    pairs[0].posB[2]=(int16_t)((bottom.z+dx.z)*MOON_SCALE);
    pairs[1].posB[0]=(int16_t)((top.x-dx.x)*MOON_SCALE);
    pairs[1].posB[1]=pairs[1].posA[1];
    pairs[1].posB[2]=(int16_t)((top.z-dx.z)*MOON_SCALE);
    pairs[0].rgbaB=pairs[1].rgbaB=color;
}

static void glow_sprite(unsigned effect,DlVec3 p,float w,float h,float bias,uint32_t rgb,float opacity){
    GlowSource s;
    if(opacity>=1&&glow_count<GLOW_MAX&&glow_project(&s,p,w,h,bias))
        glow_layer(effect,&s,w,h,rgb,opacity);
}

static inline void glow_core(unsigned effect,const GlowSource *s,float w,float h,uint32_t rgb,float opacity){
    if(s->x<=s->z+w&&s->y<=.51f*s->z+h)glow_layer(effect,s,w,h,rgb,opacity);
}

static void glow_glass(void){
    const Camera *c=glow_camera;
    if(c->eye.z<=-8.94f)return;
    float k=clampf((-c->forward.z-.16f)*1.8f,0,1)*clampf((c->eye.z+8.95f)*.55f,0,1);
    if(k<.01f)return;
    /* Feather across the leadwork onto the surrounding arch, then pick
     * out the eight pale petals with small pools of cold light. */
    DlVec3 center={0,7.28f,-8.965f};
    glow_sprite(DL_GLOW_GLASS,center,5.5f,5.5f,0,0x788fff00,40*k);
    static const float ring[8][2]={{0,1},{.707f,.707f},{1,0},{.707f,-.707f},
        {0,-1},{-.707f,-.707f},{-1,0},{-.707f,.707f}};
    for(int i=0;i<8;++i){
        DlVec3 p={2.45f*ring[i][0],7.28f+2.45f*ring[i][1],-8.94f};
        glow_sprite(DL_GLOW_GLASS,p,1.74f,1.74f,0,i&1?0x95dfff00:0x99acff00,66*k);
    }
    glow_sprite(DL_GLOW_GLASS,center,.91f,.91f,0,0xfaf9ff00,112*k);
}
static void glow_flame(DlVec3 p,float k,float size,float bias){
    GlowSource s;
    if(glow_count>=GLOW_MAX||!glow_project(&s,p,size,size*1.08f,bias))return;
    glow_layer(DL_GLOW_LAMPS,&s,size,size*1.08f,0xff761b00,117*k);
    glow_core(DL_GLOW_LAMPS,&s,size*.37f,size*.48f,0xffdc7900,190*k);
}

static void glow_lamps(const DlGame *g){
    for(int i=1;i<DL_CHAMBER_LAMPS;++i){
        float k=dl_archive.levels[i]*.25f;
        if(!k)continue;
        DlVec3 p=g->level->lights[i].position;
        if(i==1){
            /* Follow the actual flame tips on the desk, not their shared
             * gameplay light which sits high above the three wicks. */
            const DlVec3 wicks[]={{-6.548f,1.225f,-.792f},{-6.296f,1.12f,-.877f},{-6.36f,1.014f,-.612f}};
            for(int j=0;j<3;++j){
                p=wicks[j];p.y+=k*.061f;
                glow_flame(p,k,.39f,.07f);
            }
        }else if(i==7||i==11){
            p.y=2.589f+k*.06f;
            glow_flame(p,k,.47f,.08f);
            for(int sign=-1;sign<=1;sign+=2)
                glow_flame((DlVec3){p.x+sign*.372f,2.172f+.034f*sign+.06f*k,p.z},k,.4f,.08f);
        }else glow_flame(p,k,i==2?.48f:.94f,i==2?.14f:.23f);
    }
    glow_flame(g->lantern.position,clampf(g->lantern.intensity/3.8f,0,1),.76f,.18f);
}

static void glow_sun(const DlGame *g){
    float t=g->elapsed,k=dl_archive.levels[0]*.25f;
    DlVec3 sun=g->level->lights[0].position;
    if((dl_bloom.mask&DL_GLOW_SUN)&&k>0){
        float pulse=.90f+.1f*sinf(t*2.3f);
        GlowSource s;
        if(glow_project(&s,sun,1.20f*pulse,1.20f*pulse,.23f)){
            glow_layer(DL_GLOW_SUN,&s,1.20f*pulse,1.20f*pulse,0xff621200,107*k*pulse);
            glow_core(DL_GLOW_SUN,&s,.63f,.63f,0xffb12100,166*k);
            glow_core(DL_GLOW_SUN,&s,.29f,.29f,0xfff9c500,232*k);
        }
    }
    if(!(dl_bloom.mask&DL_GLOW_GLINT))return;
    /* A short flash as the eye crosses a polished facet, with a much
     * thinner horizontal arm. No post-process or framebuffer reads. */
    float face=fabsf(glow_camera->forward.z);
    float flash=clampf((face-.86f)*7.2f,0,1);
    float glint=k*flash*flash*(.62f+.38f*sinf(3.3f*t));
    glow_sprite(DL_GLOW_GLINT,sun,1.55f,.045f,.25f,0xffd06100,219*glint);
    glow_sprite(DL_GLOW_GLINT,sun,.055f,.52f,.25f,0xfff7c100,126*glint);
    if(g->lantern.intensity>0){
        float swing=clampf((sinf(t*4.7f+1.6f)-.45f)*1.82f,0,1);
        glow_sprite(DL_GLOW_GLINT,g->lantern.position,.53f,.029f,.19f,0xffe19300,188*swing*swing);
    }
    /* The cup catches a narrow reflection from the desk candles as the
     * viewer passes its eastern facet. A collected cup has no reflection. */
    float east=glow_camera->eye.x+6.20f;
    if(dl_archive.levels[1]&&east>0&&east<4){
        float angle=glow_camera->eye.z/east;
        float shine=clampf(1-34*angle*angle,0,1)*dl_archive.levels[1]*.25f;
        if(shine>.01f)for(int i=0;i<g->level->model_count;++i){
            const DlModelInstance *item=&g->level->models[i];
            if(item->role!=DL_MODEL_LOOT||!item->id||strcmp(item->id,"goblet"))continue;
            if(dl_game_model_visible(g,item)){
                DlVec3 rim=add(item->position,(DlVec3){.112f,.33f,0});
                glow_sprite(DL_GLOW_GLINT,rim,.35f,.017f,.02f,0xffdd8900,243*shine);
                glow_sprite(DL_GLOW_GLINT,rim,.022f,.092f,.02f,0xffffcd00,253*shine);
            }
            break;
        }
    }
    for(int i=7;i<=11;i+=4){
        DlVec3 p=g->level->lights[i].position;
        p.y=2.64f;
        float twinkle=clampf((sinf(t*3.6f+i)-.28f)*1.4f,0,1);
        glow_sprite(DL_GLOW_GLINT,p,.74f,.027f,.09f,0xffe49300,dl_archive.levels[i]*48*twinkle);
    }
}

__attribute__((noinline))
static void glow_begin(const DlGame *g,const Camera *camera,unsigned frame){
    glow_count=glow_effects=0;
    glow_buffer=&glow_buffers[frame];glow_camera=camera;
    if(dl_bloom.mask&DL_GLOW_GLASS)glow_glass();
    if(dl_bloom.mask&DL_GLOW_LAMPS)glow_lamps(g);
    if(dl_bloom.mask&(DL_GLOW_SUN|DL_GLOW_GLINT))glow_sun(g);
}

static void glow_draw(void){
    if(!glow_count)return;
    data_cache_hit_writeback(glow_buffer,glow_count*2*sizeof(T3DVertPacked));
    rdpq_mode_combiner(RDPQ_COMBINER1((0,0,0,SHADE),(TEX0,0,SHADE,0)));
    rdpq_mode_filter(FILTER_BILINEAR);
#ifdef DL_MERIDIAN_HYBRID
    rspq_block_run(glow_upload);
#else
    surface_t mask=surface_make_linear(glow_mask,FMT_I8,DL_GLOW_SIZE,DL_GLOW_SIZE);
    rdpq_tex_upload(TILE0,&mask,NULL);
#endif
    ++texture_uploads;
    t3d_state_set_drawflags(T3D_FLAG_SHADED|T3D_FLAG_TEXTURED|T3D_FLAG_DEPTH);
    for(unsigned i=0;i<glow_count;i+=GLOW_BATCH){
        unsigned n=glow_count-i;
        if(n>GLOW_BATCH)n=GLOW_BATCH;
        t3d_vert_load(glow_buffer->quads+2*i,0,4*n);
#ifdef DL_MERIDIAN_HYBRID
        rspq_block_run(glow_quads[n]);
#else
        for(unsigned v=0;v<4*n;v+=4){
            t3d_tri_draw(v,v+1,v+2);
            t3d_tri_draw(v,v+2,v+3);
        }
        t3d_tri_sync();
#endif
    }
    submitted_triangles+=2*glow_count;
}
