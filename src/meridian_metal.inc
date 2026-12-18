/* The three gimbals are embedded in larger prop meshes. Transparent
 * texels at (0,0) preserve all their unrelated triangles in the same draw. */
#include "meridian_metal.h"
#include "meridian_metal_data.h"

static unsigned brass_draws;
static bool brass_visible(const Camera *camera){
    DlVec3 d=sub((DlVec3){0,1.88f,-1.2f},camera->eye);
    DlVec3 center={dot(d,camera->right),dot(d,camera->up),dot(d,camera->forward)};
    return dl_render_sphere_visible(&frustum,center,.90f);
}

static void brass_uvs(GpuModel *model,const DlMesh *mesh,unsigned index,unsigned frame,DlVec3 eye){
    ++brass_draws;
    if(model->metal_valid[frame]&&!memcmp(&model->metal_eye[frame],&eye,sizeof eye))return;
    const BrassNormal *normals=brass_normals+brass_offset[index];
    const DlRenderBatches *batches=&model->mesh->batches;
    T3DVertPacked *vertices=model->vertices[frame][0];
    for(unsigned i=0;i<batches->vertex_count;++i){
        unsigned src=batches->vertices[i].source_vertex;
        const BrassNormal *n=&normals[src];
        int16_t *st=i&1?vertices[i/2].stB:vertices[i/2].stA;
        st[1]=n->row;
        st[0]=n->row?dl_brass_s(eye,mesh->vertices[src],n->nx,n->ny,n->nz):0;
    }
    data_cache_hit_writeback(vertices,batches->vertex_count/2*sizeof *vertices);
    model->metal_eye[frame]=eye;
    model->metal_valid[frame]=true;
}

static void brass_bind(void){
    /* The core dominates when lit. In its absence the other fixtures
     * determine how much warm reflection remains in the blue twilight. */
    unsigned power=dl_archive.levels[0];
    if(power)power+=4;
    else{
        for(unsigned i=1;i<DL_CHAMBER_LAMPS;++i)power+=dl_archive.levels[i];
        power=(power+(DL_CHAMBER_LAMPS-1)/2)/(DL_CHAMBER_LAMPS-1);
    }
    surface_t map=surface_make_linear((void *)brass_map[power],FMT_RGBA16,32,32);
    rdpq_mode_tlut(TLUT_NONE);
    rdpq_mode_combiner(RDPQ_COMBINER1((TEX0,SHADE,TEX0_ALPHA,SHADE),(0,0,0,SHADE)));
    rdpq_mode_filter(FILTER_BILINEAR);
    rdpq_tex_upload(TILE0,&map,NULL);
    ++texture_uploads;
}
