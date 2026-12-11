# McLaren F1 LM steering retarget

## Source observations

The private F1 LM motion pack contains 54 clips with a Driveclub Nexus header
followed by a little-endian Sony Edge `60AE` payload. The tested clips use sparse
120 Hz joint tracks. Rotation keys in the observed packing occupy six bytes
and reconstruct an XYZW unit quaternion from three stored components and the
omitted component index. Joint remaps distinguish constant channels from
sampled channels. Use the frame-block masks and their timeline offsets when
reading sparse samples.

The associated `60SE` skeleton contains 218 joint hashes, parent links and rest
transforms. Lowercase ASCII CRC32 followed by XOR with `0xffffffff` matched all
218 names available in the local donor skeleton. The parent graph also matched
that skeleton. The local Blender check reopened three Actions and verified
motion on the wrists and all 30 finger and thumb joints. Validation covers the observed fixed-width formats in the F1 LM pack. Some switch variants contain abrupt arm-track
changes that need comparison with in-game playback. [Public Edge layout
reference](https://github.com/Nacholmo/sinhonor/blob/main/crates/edge_anim/src/lib.rs)

## Blender retarget checks

Use the source rest and action transforms to recover local rotation deltas.
Convert those deltas to the target bone rest bases before retargeting. Preserve
the source skin weights and bone lengths. The wet-pass scene uses the decoded
finger motion during release and feeds the wrist path from its own physics
bake. The production steering wheel mesh is the contact reference.

Measure grip on the armature-deformed mesh in wheel space. Read separate
contact gaps at the palm pad and thumb and check penetration for the entire
hand. The first fitted pose at frame 249 placed the nearest pads within about
1 mm of the rim. It still put part of the index and middle finger bases more
than 13 mm inside the wheel. Independent rays from these vertices encountered
outward-facing wheel surfaces in six directions. This reproduces a retargeting
defect in Blender after the rotation curves have been recovered.

Check the direction of each finger segment. The base needs to pass around the
outside of the tube before the next segments curl behind it. Verify both the
resting grip and the handoff at integer frames and shutter samples. Record
contact gaps, penetration depths and a cropped frame sequence through the
catch. A clear cockpit frame alone can hide a penetrated finger behind the rim.

## Wet pass validation

The revised hold uses a stable finger shape with independent thumb and finger
spacing. Pose the first phalanges to clear the outer rim before the later
joints curl around its back. During a handoff the departing hand travels
around the rim while the other keeps contact. This preserves the original bone
lengths and recovered phalange weights. The reduced rig combined the source
wrist and palm influences. The released hand used the recovered finger
animation.

The evaluated Blender 5.2.3 scene was sampled across 214 cockpit frames and 104
additional shutter poses. At frame 249 the mean gaps for the four closest palm
vertices are approximately 0.9 mm and 1.1 mm. At frame 543, which reaches 338
degrees of opposite lock, they are approximately 2.0 mm and 0.7 mm. A six-ray
inside check found no rim penetration above 0.85 mm at either of those two
frames. Retain the sampling tolerance and wheel-space scale with these
measurements when comparing a later Blender edit.

## Motion review

The 338-degree cut was rejected in playback. Late steering changed from +43
degrees to -299 degrees in seven frames at 24 fps. Tight hand-to-rim contact
and reproducible physics did not make that action appropriate to this road.
The earlier controller imposed an opposite-lock hold over the measured slip.

The subsequent pass plans entry speed from the guide curve and lets the
four-contact vehicle response determine the amount of correction. The
steering-wheel maximum is 21.8 degrees, with a peak rate of 37.9 degrees per
second. The hands stay planted over that range. The full 720-frame input
replay reproduced the chassis and steering bake. These are observations for
this bend and camera edit. Use a timed cockpit and exterior playback to
qualify the next edit before committing a full render.

## Mesh and skeleton binding

The visible 6,469-vertex donor body imported to Blender with zero vertex
groups and no armature modifier. The position buffers and animation curves
were verified independently. A complete skinned driver also needs the
draw-call joint palette, the vertex influence weights, bind transforms and
the original parent chain.

The first Blender retarget merged palette slots 8–10 on one hand and 44–46 on
the other into a single grip bone. In the source those three slots correspond
to the wrist, palm and secondary palm. The ring and little finger roots
follow the palm branches. Driving them directly from the wrist changes the
skin deformation even when the recovered phalange curves retain their
original values. A wheel-intersection test cannot validate that hierarchy.

The replacement binding gives the three influences separate joints and
restores their original parenting. Verify that a full donor grip looks
credible in neutral pose, then fit that pose to the steering wheel. Use the
forearm movement to support the wrist and keep the donor finger shapes
through the fit.

## Planted grip and wrist deformation

The corrected palm hierarchy still left a crease where the forearm and hand
met. A separate distal forearm weight band from the donor mesh helps carry
that transition. Blend its pose between the forearm and wrist and enable
volume preservation on the Armature modifier. For the opposed grip, transfer
the accepted pose across the wheel in wheel space and reflect the source rest
basis as well. A reflection of only the visible pose changes the hand's
handedness and gives the finger joints the wrong axes.

Fit the mirrored pose back to the actual rim and solve both forearms from
those contacts. The final 720-frame replay uses continuously interpolated
road position, with 22.6 degrees of peak steering-wheel rotation and a peak
rate of 35.4 degrees per second. Both hands can hold the rim through that
range. The evaluated rig showed no rim penetration of 0.8 mm or more and no
overlap between the isolated finger surfaces in 124 samples across the two
cockpit shots, including fractional frames. This validates the planted grip
used in the cut. A hand release would need a new contact and motion review.

The original source clips and production render evidence stay in the private workspace.
