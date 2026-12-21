# Usage

*Back to the [README](../README.en.md) · Deutsch: [bedienung.md](bedienung.md)*

![Pixelkorn with the NES system profile: the cards on the left, source and result with the CRT look switched on in the middle, the eight colours of the result on the right](bilder/en/systemprofil-crt.png)

- **Load an image**: drop it onto the window, open it with Ctrl+O or paste it from the clipboard
  with Ctrl+V.
- **Preset**: the top card sets all controls to a saved preset; "Save …" stores the current
  values under a name, "Delete …" removes the selected one after a confirmation. Applying can be
  undone, the crop stays. The files live in the `voreinstellungen` folder next to
  `pixelkorn.json` ([stapel.en.md](stapel.en.md)).
- **Batch**: "Batch …" in the "Source" card converts many images with the current controls –
  choose images or drop them onto the batch window, choose a target folder, start. Optionally
  with a shared palette and a sprite sheet; the window shows progress, a cancel button and a
  list of the files that failed.
- **Adjust**: the cards on the left follow the processing chain. After every change Pixelkorn
  recalculates in the background; the window stays responsive.
- **System profile**: the card below "Source" picks a system and its mode. Pixelkorn then fits
  the image into its resolution ("Fit to system profile" under Grid; width, height or block size
  compute smaller) and takes the system's colours – the "Colours" card is locked meanwhile. When
  saving, "System pixel shape" makes non-square pixels as wide and tall as the system showed
  them; for square pixels the option is disabled. The list shows custom profiles first, then the
  built-in ones, both in alphabetical order. "New profile …" creates a custom profile, with the
  selected one as the template; "Edit …" changes or deletes a custom one ([profile.en.md](profile.en.md)). Custom
  profiles are JSON files in the `profile` folder next to `pixelkorn.json`; Pixelkorn names
  faulty ones at start-up.
- **Crop**: the "Crop" button below the source or the C key switches it on, Esc ends it. When on,
  drag a rectangle over the image: only that part of the source is converted. Another rectangle
  crops the selection further, "Full image" removes the crop. It applies to the current image
  only and is not saved.
- **Undo**: Ctrl+Z or ↶ takes back the last change to the settings or the crop, Ctrl+Y or ↷
  restores it, up to 200 steps. A dragged slider counts as one step. "Reset all" sets every
  setting back to its default and can be undone as well. A new image starts a new history.
- **Preview**: source and result are shown side by side and stay on the same spot when you drag.
  Under "View" you can switch to "Split": one area with the source on the left and the result on
  the right, divided by a line with a round handle that you drag with the mouse; double-clicking it
  puts it back in the middle. Zoom in whole steps with the selection above the preview, with
  Ctrl+Plus and Ctrl+Minus or with the mouse wheel around the spot under the pointer; Ctrl+0 fits
  the image, a double-click in the image switches between fit and close-up. For very large results
  the zoom list offers only the levels the preview can still show; the highest is the one actually
  possible. A new image starts fitted again; the slider values
  stay.
- **Grid lines**: show the pixel borders on the result and the grid used on the source – so you can
  see whether the cells hit the blocks of the source. They appear from 4× zoom. If the system
  profile limits the colours per cell (C64, TMS9918A) or per tile (NES, Sega, SNES, Game Boy,
  PC Engine), the result also shows the cell or tile borders in black and white, from 4 screen
  pixels per cell.
- **Colour picker**: the "Colour picker" button above the preview or the I key switches it on, Esc
  ends it. While it is on, the pointer shows an eyedropper and above the image you see position,
  colour and share of the result for the pixel under it. A click pins the colour and highlights it
  in the colour list. Dragging always moves the preview; without the picker a click in the image
  does nothing.
- **Colour list**: next to the preview, every colour of the result by frequency; clicking a row
  highlights the colour and shows the contrast of every other colour to it (WCAG); ▲ marks pairs
  below 3 : 1. The list can be hidden above the preview.
- **Sprite**: “Transparent background” makes one colour of the result transparent. “This colour”
  takes the result colour closest to the chosen one; “Colour …” chooses it, “Held colour” takes
  the colour held with the pipette or the colour list. “Corner colour” takes the most frequent
  colour of the four corners. “Only from the edge” keeps the same colour inside the motif, such
  as eyes. If the setting has no effect – all corners already transparent or the colour not
  connected to the edge – the status line says so. Without colour limits per cell or tile and
  without HAM the colour leaves the palette once it appears nowhere. This happens before the
  outline, so the outline surrounds the sprite. “Crop to
  content” then removes the transparent border except for the set pixels; with colour limits per
  cell or tile the crop stays on their grid, with HAM it only cuts top and bottom.
- **CRT**: The “CRT” box above the preview shows the result as on a tube screen, from 3× zoom.
  The “CRT” card sets the scanlines (dark gaps between the picture lines; bright pixels fill
  them more, like the wider beam of a real tube), the mask (stripes as on Trinitron, shadow mask
  or none) and the glow around bright areas. Transparent areas appear black. “Save CRT image …”
  stores the look as PNG, scaled as under “Scale”, at least 3×, and with “System pixel
  shape” also in that shape. “Save image” stays pixel art, and the CRT image does not count as
  a saved result.
- **Save**: Ctrl+S saves the image, Ctrl+Shift+S the palette. The dialog suggests a free file
  name, in the folder of the template or in the one last saved to; that folder applies until the
  next template, also after switching systems. If the result has changed since it was last saved, Pixelkorn asks before a new image,
  before "Clear" and before closing: Save, Discard or Cancel.
- **Clear**: removes source and result from the window; the settings stay. This cannot be undone,
  so Pixelkorn asks first.
- **Language and theme**: German or English, light or dark, switchable at the top right.
- **Help**: every control explains itself in a tooltip when the pointer rests on it or you reach
  it with the Tab key. A click anywhere in the window closes it; otherwise it goes away after ten
  seconds.

Settings and window size are kept in `pixelkorn.json` next to the program, or in your user
folder if the program folder is read-only. Older versions of Pixelkorn skip settings of newer
versions that they do not know. `pixelkorn_fehler.log` is only created there when
the first error occurs.
