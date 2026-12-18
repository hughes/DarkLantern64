#ifndef DL_MERIDIAN_PRELOAD_H
#define DL_MERIDIAN_PRELOAD_H

#include <libdragon.h>
#include <malloc.h>
#include <stdlib.h>
#include "mission.h"

/* One aligned read after the Expansion Pak and DFS checks. The caller
 * decides whether to fall back or require the data for a capture. */
static void *chamber_preload(const char *path,int bytes,uint32_t checksum){
    uint32_t rom=dfs_rom_addr(path)&UINT32_C(0x1fffffff);
    if(!rom||(rom&1)||dfs_rom_size(path)!=bytes)return NULL;
    void *data=memalign(16,bytes);
    if(!data)return NULL;
    data_cache_hit_invalidate(data,bytes);
    dma_read_raw_async(data,rom,bytes);
    dma_wait();
    if((dl_mission_crc32_update(UINT32_MAX,data,bytes)^UINT32_MAX)!=checksum){
        free(data);
        return NULL;
    }
    return data;
}

#endif
