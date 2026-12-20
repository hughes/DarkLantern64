#ifndef DL_STATUS_NUMBER_H
#define DL_STATUS_NUMBER_H
#include <math.h>
#include <stdio.h>
#include <stdint.h>

/* Telemetry only. All callers pass float. Scaling its 24-bit significand
 * by 100 or 1000 is exact in double. Round ties to even as printf does. */
static inline char *dl_status_number(char buf[48],float value,unsigned digits){
    if(!(fabsf(value)<1000000.0f)){
        snprintf(buf,48,"%.*f",(int)digits,(double)value);
        return buf;
    }
    double exact=(double)fabsf(value)*(digits==2?100:1000);
    unsigned scaled=(unsigned)exact;
    double fraction=exact-scaled;
    if(fraction>.5||(fraction==.5&&(scaled&1)))++scaled;
    char *p=buf+47;
    *p='\0';
    for(unsigned n=0;n<digits;++n){
        *--p='0'+scaled%10;scaled/=10;
    }
    *--p='.';
    do{*--p='0'+scaled%10;scaled/=10;}while(scaled);
    if(signbit(value))*--p='-';
    return p;
}
#define DL_STATUS_2(x) dl_status_number((char[48]){0},(x),2)
#define DL_STATUS_3(x) dl_status_number((char[48]){0},(x),3)
#endif
