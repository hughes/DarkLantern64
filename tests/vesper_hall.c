/* Play Vesper Hall through ordinary collision, AI and use input at 60 Hz.
 * Navigation points steer the player, never teleport it or modify game state. */
#include "demo_level.h"
#include <math.h>
#include <stdio.h>

static DlGame game;
static int go(float x,float z){
    for(int ticks=0;ticks<300&&!game.caught;++ticks){
        float dx=x-game.player.x,dz=z-game.player.z;
        float distance=sqrtf(dx*dx+dz*dz);
        if(distance<.04f)return 1;
        float s=sinf(game.yaw),c=cosf(game.yaw);
        DlInput input={.forward=(s*dx+c*dz)/distance,.strafe=(s*dz-c*dx)/distance};
        dl_game_update(&game,&input,1.f/60);
    }
    fprintf(stderr,"Blocked or caught at %.3f %.3f toward %.3f %.3f\n",game.player.x,game.player.z,x,z);
    return 0;
}
int main(void){
    if(!dl_game_start(&game,&dl_demo_level,-1)||!go(2.45f,-.22f))return 1;
    dl_game_update(&game,&(DlInput){.use=true},1.f/60);
    if(!game.door_open||!go(.76f,-.25f)||!go(0,-5.99f))return 2;
    dl_game_update(&game,&(DlInput){.use=true},1.f/60);
    if(!game.complete||game.caught)return 3;
    printf("Vesper Hall completed in %.3fs\n",game.elapsed);
    return 0;
}
