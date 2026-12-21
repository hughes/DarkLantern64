#ifndef DARKLANTERN_RENDER_DISPLAY_H
#define DARKLANTERN_RENDER_DISPLAY_H

#ifndef DL_DISPLAY_WIDTH
#define DL_DISPLAY_WIDTH 320
#endif
#ifndef DL_DISPLAY_HEIGHT
#define DL_DISPLAY_HEIGHT 240
#endif

/* Snap shared HUD and background edges identically in framebuffer pixels. */
static inline int dl_frame_x(int x){
    return DL_DISPLAY_WIDTH==320 ? x : (x*DL_DISPLAY_WIDTH+160)/320;
}
static inline int dl_frame_y(int y){
    return DL_DISPLAY_HEIGHT==240 ? y : (y*DL_DISPLAY_HEIGHT+120)/240;
}
#if defined(N64) && DL_DISPLAY_WIDTH == 512 && DL_DISPLAY_HEIGHT == 240
#define DL_WIDE_HUD 1
struct rdpq_textparms_s;
void dl_hud_print(const struct rdpq_textparms_s *parms,int x,int y,const char *text);
void dl_hud_printf(const struct rdpq_textparms_s *parms,int x,int y,const char *fmt,...)
    __attribute__((format(printf,4,5)));
#else
#define dl_hud_print(parms,x,y,text) \
    rdpq_text_print((parms),1,dl_frame_x(x),dl_frame_y(y),(text))
#define dl_hud_printf(parms,x,y,...) \
    rdpq_text_printf((parms),1,dl_frame_x(x),dl_frame_y(y),__VA_ARGS__)
#endif

#endif
