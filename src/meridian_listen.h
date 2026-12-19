#ifndef DL_MERIDIAN_LISTEN_H
#define DL_MERIDIAN_LISTEN_H

/* Only the listening take cues this action. At 60 Hz the last 16 ticks
 * coast for eight ticks' worth of travel, reaching the left heel exactly
 * two strides from spawn. Keep the world clock running during the hold. */
#define DL_LISTEN_START 4.4f
#define DL_LISTEN_END 10.8f
#define DL_LISTEN_RAMP (16.f/60.f)

static inline float dl_listen_pace(float time) {
    float t = (time < DL_LISTEN_START ? DL_LISTEN_START-time : time-DL_LISTEN_END) / DL_LISTEN_RAMP;
    if (t <= 0) return 0;
    if (t >= 1) return 1;
    return t*t*(3-2*t);
}
#endif
