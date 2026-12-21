/* Update just the alpha bytes of an already lit big-endian RRGGBBAA
 * buffer. Its slot's RSP fence has completed before entering this pass. */
static void gpu_fixed_alpha(const DlGame *g,unsigned i,unsigned frame,const Camera *camera){
    const FogMap *map=&gpu_fixed.fog[i];
    const DlEnvironment *env=&g->level->environment;
    float start=env->fog_near,range=env->fog_far-start;
    float x=camera->eye.x,z=camera->eye.z,dx=camera->forward.x,dz=camera->forward.z;
    uint8_t alpha[256];
    for(unsigned j=0;j<map->count;++j){
        FogPoint p=map->point[j];
        alpha[j]=gpu_fog_depth((p.x-x)*dx+(p.z-z)*dz,start,range);
    }
    GpuModel *model=gpu_models[i];
    unsigned pairs=model->mesh->batches.vertex_count/2;
    const uint8_t *slot=map->slot;
    for(unsigned side=0;side<1u+g->level->models[i].double_sided;++side){
        T3DVertPacked *out=model->vertices[frame][side];
        for(unsigned p=0;p<pairs;++p){
            ((uint8_t *)&out[p].rgbaA)[3]=alpha[slot[2*p]];
            ((uint8_t *)&out[p].rgbaB)[3]=alpha[slot[2*p+1]];
        }
        data_cache_hit_writeback(out,pairs*sizeof *out);
    }
}

/* A frame slot owns the matrices and colors it last submitted. Keep
 * visibility with that slot and reuse it only under an identical camera.
 * Even then every visible run is submitted to the RSP in authored order. */
static __attribute__((noinline)) void gpu_fixed_run(const DlGame *g,unsigned first,unsigned end,unsigned frame,
                          const Camera *camera,const DlPacketView *view,bool same_view,unsigned revision,
                          T3DMat4FP *orientation,float *units,int *texture,int *flags){
    enum { DRAW=1, FOG=2 };
    DlProfileMark start=dl_profile_mark();
    uint8_t *state=gpu_fixed.state[frame];
    if(!same_view)for(unsigned i=first;i<end;++i){
        GpuModel *model=gpu_models[i];
        ModelCache *cache=&models[i];
        DlVec3 rel=sub(cache->bounds_center,camera->eye);
        DlVec3 center={dot(rel,camera->right),dot(rel,camera->up),dot(rel,camera->forward)};
        state[i]=0;
#ifndef DL_DISABLE_MODEL_CULL
        if(!dl_render_sphere_visible(&frustum,center,cache->bounds_radius))continue;
#endif
        if(model->command_count==1){
            gpu_fixed.single_tests[frame]+=1+g->level->models[i].double_sided;
#ifndef DL_DISABLE_MODEL_CULL
            /* A point in both the frustum and the packet box witnesses
             * overlap. Only borderline boxes need four support tests.
             * This can only send extra geometry to the clipper. */
            if(!(gpu_fixed.centered[i]&&fabsf(center.x)<=center.z*frustum.horizontal&&
                 fabsf(center.y)<=center.z*frustum.vertical)){
                DlVec3 eye=sub(camera->eye,model->transform.pose.position);
                if(dl_packet_in_range(eye)&&!dl_packet_visible(view,eye,model->packets))continue;
            }
#endif
        }
        state[i]=DRAW|(center.z+cache->bounds_radius>g->level->environment.fog_near?FOG:0);
        gpu_translate(model,camera,orientation,units,frame,i);
    }
    dl_profile_record(DL_PROFILE_TRANSFORMS,start);
    start=dl_profile_mark();
    for(unsigned i=first;i<end;++i){
        if(!state[i])continue;
        GpuModel *model=gpu_models[i];
        bool fog=state[i]&FOG;
        if(model->color_state[frame]!=(int)revision||model->color_fog[frame]!=fog)
            gpu_update_colors(g,i,frame,false,0,fog,camera);
        else if(fog&&!same_view){
            if(!camera->forward.y&&gpu_fixed.fog[i].point){
                DlProfileMark mark=dl_profile_mark();
                gpu_fixed_alpha(g,i,frame,camera);
                gpu_color_ticks+=animation_elapsed_ticks(mark);
            }
            else gpu_update_colors(g,i,frame,false,0,true,camera);
        }
    }
    dl_profile_record(DL_PROFILE_LIGHTING,start);
    start=dl_profile_mark();
    for(unsigned i=first;i<end;++i){
        if(!state[i])continue;
        const DlModelInstance *instance=g->level->models+i;
        GpuModel *model=gpu_models[i];
        ++visible_models;
        transformed_vertices+=g->level->meshes[instance->mesh].vertex_count;
        int t=gpu_fixed.texture[i];
        if(t!=*texture){
            if(*texture<0||t<0)rdpq_mode_combiner(t>=0?RDPQ_COMBINER_TEX_SHADE:RDPQ_COMBINER_SHADE);
            if(t>=0){rspq_block_run(gpu_sprites[t]);++texture_uploads;}
            *texture=t;
        }
        t3d_matrix_set(model->matrices[frame],false);
        for(int side=0;side<1+instance->double_sided;++side){
            int draw=T3D_FLAG_SHADED|T3D_FLAG_DEPTH|(t>=0?T3D_FLAG_TEXTURED:0)|
                     (side?T3D_FLAG_CULL_FRONT:T3D_FLAG_CULL_BACK);
            if(*flags!=draw){t3d_state_set_drawflags(draw);*flags=draw;}
            t3d_segment_set(T3D_SEGMENT_1,model->vertices[frame][side]);
            if(model->command_count==1){
                rspq_block_run(model->commands[0]);
                ++gpu_packets_drawn;
                unsigned faces=model->packets[0].indices/3;
                gpu_packet_triangles+=faces;
                submitted_triangles+=faces;
            }else gpu_draw_packets(model,instance,view,camera->eye);
        }
    }
    dl_profile_record(DL_PROFILE_TRIANGLES,start);
}
