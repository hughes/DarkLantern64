/* Diagnostic only, after rspq_wait(). Export every RGB555 bit of the viewport.
 * The low framebuffer bit is coverage, as in tools/capture_ares.py. */
static void meridian_movie_frame(surface_t *display, int id) {
    /* Frequent signed differences between adjacent packed colours. Large
     * differences use literals. Keep in sync with tools/meridian_movie.py. */
    static const uint16_t steps[] = {
        1, 2, 31, 32, 33, 34, 65, 66, 991, 992, 1023, 1024, 1025, 1026,
        1055, 1056, 1057, 1058, 1089, 1090, 1091, 2047, 2048, 2049,
        2079, 2080, 2081, 2082, 2112, 2113, 2114, 3104, 3105, 3137, 3138
    };
    enum { LIMIT = 3138 };
#ifdef DL_MERIDIAN_HYBRID
    /* Keep this capture-only scratch out of the 3 MiB startup image. */
    static uint8_t *codes;
    if(!codes)codes=calloc(2*LIMIT+1,1);
    assertf(codes,"Cannot allocate Meridian capture codebook");
#else
    static uint8_t codes[2*LIMIT+1];
#endif
    for (unsigned i = 0; i < sizeof steps / sizeof steps[0]; ++i) {
        codes[LIMIT + steps[i]] = 49 + 2*i;
        codes[LIMIT - steps[i]] = 50 + 2*i;
    }

    uint32_t sum = 0, weighted = 0;
    debugf("DL64M+%d\n", id);
    /* Each line resets the predictor to black. Tag with the source Y.
     * Leave three pad bytes for the final word read by libdragon ISViewer. */
    uint8_t row[9 + 3*SCREEN_W + 1 + 3] = "DL64M000:";
#ifdef DL_MERIDIAN_COMPARE
    for (int y = 0; y < SCREEN_H; ++y) {
#else
    for (int y = VIEW_TOP; y < VIEW_BOTTOM; ++y) {
#endif
        row[5] = '0'+y/100;
        row[6] = '0'+y/10%10;
        row[7] = '0'+y%10;
        uint8_t *dest = row+9;
        const uint16_t *pixels = (const uint16_t *)((const uint8_t *)display->buffer + y*display->stride);
        int last = 0;
        for (int x = 0; x < SCREEN_W; ++x) {
            int rgb = pixels[x] >> 1;
            sum += rgb;
            weighted += sum;
            if (rgb == last) {
                /* Codes 33..48 repeat 1..16 pixels. No other token, literal
                 * digit or row prefix ends in this range. */
                if (dest[-1] < 48) ++dest[-1];
                else *dest++ = 33;
            } else {
                unsigned index = LIMIT + rgb - last;
                unsigned code = index < sizeof codes ? codes[index] : 0;
                if (code) *dest++ = code;
                else {
                    *dest++ = 119 + (rgb >> 12);
                    *dest++ = 63 + ((rgb >> 6) & 63);
                    *dest++ = 63 + (rgb & 63);
                }
                last = rgb;
            }
        }
        *dest++ = '\n';
        dest[0] = dest[1] = dest[2] = 0;
        ssize_t written = write(STDERR_FILENO, row, dest-row);
        (void)written;
    }
    debugf("DL64M-%d %08lx %08lx\n", id, (unsigned long)sum, (unsigned long)weighted);
}
