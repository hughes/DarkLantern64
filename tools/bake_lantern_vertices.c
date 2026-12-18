/* Host-only Lantern Lab worker. Preserve the generated model, triangle and
 * corner order so the runtime can index directly from its triangle cache. */
#include "static_lighting.h"
#include "content_limits.h"
#include "demo_level.h"
#include <stdio.h>

static bool bake(FILE *file){
    const DlLevel *level=&dl_demo_level;
    if(!level->environment.enabled||level->object_count||level->enemy_count||
       !level->model_count||level->light_count!=2||level->lights[0].position.x>=level->lights[1].position.x)
        return false;
    DlLevel base=*level,warm=*level;
    base.light_count=0;
    warm.environment.ambient=(DlVec3){0};
    warm.environment.moon_intensity=0;
    warm.light_count=1;
    DlLevel cool=warm;
    cool.lights=level->lights+1;
    const DlLevel *passes[]={&base,&warm,&cool,level};
    static DlVec3 samples[4][DL_MAX_SCENE_TRIANGLES][3];
    for(int i=0;i<level->model_count;++i){
        const DlModelInstance *model=&level->models[i];
        if(model->role!=DL_MODEL_STATIC||model->double_sided)return false;
        for(int pass=0;pass<4;++pass){
            if(!dl_static_lighting_front(passes[pass],i,false,samples[pass],DL_MAX_SCENE_TRIANGLES))
                return false;
        }
        int count=level->meshes[model->mesh].index_count/3;
        for(int t=0;t<count;++t)for(int c=0;c<3;++c){
            DlVec3 a=samples[0][t][c],b=samples[1][t][c],d=samples[2][t][c],full=samples[3][t][c];
            /* The original kernel adds base, left and right in this order. */
            if(a.x+b.x+d.x!=full.x||a.y+b.y+d.y!=full.y||a.z+b.z+d.z!=full.z)return false;
            float row[]={a.x,a.y,a.z,b.x,b.y,b.z,d.x,d.y,d.z};
            if(fwrite(row,sizeof row,1,file)!=1)return false;
        }
    }
    return true;
}

int main(int argc,char **argv){
    if(argc!=2)return 2;
    FILE *file=fopen(argv[1],"wb");
    if(!file){perror(argv[1]);return 3;}
    bool ok=bake(file);
    if(fclose(file)!=0||!ok){
        fprintf(stderr,"Lantern Lab requires a static single-sided scene with two additive lights in left/right order.\n");
        return 4;
    }
    return 0;
}
