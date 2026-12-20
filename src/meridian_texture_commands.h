#ifndef DL_MERIDIAN_TEXTURE_COMMANDS_H
#define DL_MERIDIAN_TEXTURE_COMMANDS_H

/* libdragon's SET_TEXTURE_IMAGE helper normally dispatches an RSP command
 * to add the address lookup slot. Slot zero always adds zero. Inside a
 * recorded block a known physical address can go straight into its static
 * RDP stream. Retain the SDK's autosync bookkeeping and all other fixups.
 * The linker wrap is confined to the hybrid ROM (see tools/build.py). */
extern void __real___rdpq_fixup_write8_syncchange(uint32_t,uint32_t,uint32_t,uint32_t);
extern void __rdpq_write8_syncchange(uint32_t,uint32_t,uint32_t,uint32_t);
void __wrap___rdpq_fixup_write8_syncchange(uint32_t cmd,uint32_t hi,uint32_t lo,uint32_t sync){
    if(rspq_block && cmd==RDPQ_CMD_SET_TEXTURE_IMAGE && !(lo&0xff000000u)){
        __rdpq_write8_syncchange(cmd,hi,lo,sync);
        return;
    }
    __real___rdpq_fixup_write8_syncchange(cmd,hi,lo,sync);
}

/* Runtime palette addresses are unavailable during recording. Send just
 * SYNC_PIPE and SET_TEXTURE_IMAGE (RGBA16, 256 x 1) as an RDP list.
 * Each list owns one cache line until the same framebuffer returns. */
enum { DL_PALETTE_COMMANDS=160 };
typedef struct { uint32_t sync,zero,image,address; } DlPaletteCommand;
_Static_assert(sizeof(DlPaletteCommand)==16,"Palette command stride");
static inline void dl_palette_command(DlPaletteCommand *dst,uint32_t address){
    *dst=(DlPaletteCommand){
        (0xc0u|RDPQ_CMD_SYNC_PIPE)<<24,0,
        ((0xc0u|RDPQ_CMD_SET_TEXTURE_IMAGE)<<24)|(FMT_RGBA16<<19)|255u,address
    };
}
#endif
