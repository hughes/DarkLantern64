# Meridian prelit overlay

The hybrid Meridian build applies `0002-prelit.patch` after the shared
[perspective precision patch](../patches/README.md) in a separate
`build/tiny3d-prelit-source` directory. The normal Tiny3D checkout,
stock build directory and SDK are independent of that stage.

## Vertex contract

Meridian supplies RGBA, fog alpha and texture coordinates per vertex.
The CPU also computes the animated lighting and moving brass reflections.
The specialized RSP loop keeps the ambient multiply, paired fixed-point
projection, corrected reciprocal, clip flags, UVs and depth. It omits the
normal matrix normalization, normal unpack and transform, per-light loop,
native fog calculation and vertex effect dispatch. The public setters reject
nonzero light counts, native fog and vertex effects on this overlay. A scene
that uses those features must select the standard library.

The patch edits the assembly consumed by the pinned build, without
regenerating it from RSPL. Recheck register liveness, branch delay slots
and the clipping overlay addresses before changing the pinned revision.
The assembled main code is 3,688 bytes. The unchanged clipping overlay
is 2,840 bytes. Both use the same 4 KiB DMEM layout.

The vertex loop saves the two W values in lanes 3 and 7 of `v01:v02`
before the reciprocal instructions overwrite those lanes in `v05:v06`.
The original clip coordinates still go to DMEM. The Newton step uses
the saved values directly, avoiding four halfword reloads per pair.
It preserves the other input lanes and uses `v01:v09` for the corrected
reciprocal. Projection broadcasts the two W lanes from those registers.

The explicit clears of `v02` and `v03` after reciprocal refinement are
intentional. The regular normal and fog paths left zeros in the unused
lanes on this scene. The triangle and clipping code subsequently performs
partial vector loads. Removing the clears changed 117 pixels in four
of the 75 Vigil samples. Keep the original texture coordinate precision
and repeat the clipped edge comparisons after rescheduling this loop.

## Independent triangle lists

Bit 31 of the second strip command word selects an independent list.
The low half remains the aligned DMEM destination. The remaining 15 bits
of the high half give the byte count. Each face contains three converted
16-bit vertex addresses. The CPU clears the strip terminator, and the
RSP advances by six bytes per face. Clipping and rejection return to
the next triple using the existing saved pointer and return address.
Ordinary strips retain their alternating winding and restart processing.

The packet builder accounts for both the transformed vertex range and
the padded index DMA. A packet that skips a gap still reserves that gap
in DMEM, preserving the original indices. Each packet synchronizes before
the next vertex load can reuse the buffer.

## Short inline lists

Commands 0xC, 0xD and 0xE carry six, four and two independent faces
respectively. Their sizes including the header are 40, 28 and 16 bytes.
The low byte of the header counts payload bytes. The RSP queue cursor
already points past the command when the handler runs. Subtracting the
payload length gives the first halfword in the input buffer. This lets
the same list loop process all 70 transformed vertices without index DMA.
The last odd face uses `t3d_tri_draw`. Keep the sync after each batch.

Use these on the ordinary low-priority queue or while recording blocks.
An experimental eight-face command took 13 words and triggered the
buffer-end assertion during a walking capture. In the tested libdragon
version a short write can start exactly 16 words from the end. After
the write, switching buffers appends two trailer words and checks
`prev + 1 < end`. At that boundary a 13-word write fails the strict
check. The largest current command is 10 words. The high-priority queue
has separate prologues and epilogues and is outside this contract.

## Comparing overlays

Run `python tools/meridian_hybrid.py --compare-rsp` to keep the hybrid
geometry and lighting code constant across the two timing builds.
The `base` results use the shared precision patch and `static` adds
the prelit overlay. Use the normal study and `--lamp-views` separately
to compare against the standard renderer's images. The reported frame
times include the CPU and queue waits and do not measure isolated RSP
cycles.
