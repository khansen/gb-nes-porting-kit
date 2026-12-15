# First playable checks

1. **Cartridge and reset.** Check the [target](pack.json) and vectors.
   The empty stub exercises packaging. Initialize the hardware on power and
   Reset before the first picture. Test both RAM patterns and all corruptions
   with [startup-pilot](README.md).
2. **Frame the title.** Compare the full title including both horizon
   extensions and both bezels. Keep all 160×144 source pixels in the
   [specified rectangle](REQUIREMENTS.md#picture).
3. **Separate field and status display.** Start the field at X 0 and the
   HUD at X 48. Verify a stationary screen before advancing the camera.
   Check objects with background priority against both open sky and
   scenery. Reversing the pattern bitplanes can change which pixels
   count as transparent even when the palette looks correct.
4. **Separate input sources.** Let the demonstration supply movement.
   Keep physical Start available to interrupt it and use a fresh edge for
   the subsequent game. Run the attract pilot without a CPU binding.
5. **Declare the [play event](INTERFACE.md#replay-binding).** Start with
   a fixed entry common to play and pause. Check the count around a pause
   before diagnosing a movement difference. Compare effects on the next
   picture separately from the time of the controller read.
6. **Review the [coverage map](requirements.json).** The gate stops early
   in 1-1. Validate scrolling, object removal at the wider edges, pressure,
   rewards, transitions and audio separately. Follow the
   [completion checklist](../../docs/TESTING.md#before-calling-a-port-complete)
   for broader evidence.
