/** The editor's keyboard shortcuts, for the help panel (press ? in the editor). Keep in step with the key handler in the editor page. */
export type Shortcut = { keys: string; does: string };
export const SHORTCUT_GROUPS: { title: string; items: Shortcut[] }[] = [
  { title: "Playback", items: [
    { keys: "Space", does: "Play / pause" },
    { keys: "J  K  L", does: "Shuttle back / stop / forward (press again for faster)" },
    { keys: "← →", does: "One frame back / forward" },
    { keys: "Shift + ← →", does: "One second back / forward" },
    { keys: "Home  End", does: "Jump to the start / end" },
  ] },
  { title: "Range", items: [
    { keys: "I  O", does: "Set the range start / end at the playhead" },
    { keys: "X", does: "Clear the range" },
    { keys: "Shift + X", does: "Set the range to the section between the markers around the playhead" },
  ] },
  { title: "Editing", items: [
    { keys: "S", does: "Split the selected clip(s) at the playhead" },
    { keys: "Shift + S", does: "Split every clip on every unlocked track" },
    { keys: "[  ]", does: "Trim the selected clip's start / end to the playhead" },
    { keys: "Delete", does: "Delete the selected clip(s)" },
    { keys: "Shift + Delete", does: "Delete and close the gap (ripple)" },
    { keys: "N", does: "Turn snapping on / off" },
    { keys: "M", does: "Add a marker at the playhead (or remove the one there)" },
    { keys: ",  .", does: "Jump to the previous / next marker" },
  ] },
  { title: "Selection", items: [
    { keys: "Click", does: "Select a clip" },
    { keys: "Shift / Ctrl + click", does: "Add or remove a clip from the selection" },
    { keys: "Alt + click", does: "Pick one title of a group or template (a plain click picks up the whole set)" },
    { keys: "Ctrl + G", does: "Group the selected clips (Ctrl + Shift + G: ungroup)" },
    { keys: "Shift + drag", does: "Draw a box to select the clips it touches" },
    { keys: "Double-click a selected clip", does: "Add a volume point there (height sets the level)" },
    { keys: "Drag a volume point", does: "Change its time and level (selected clip)" },
    { keys: "Double-click a volume point", does: "Remove it" },
    { keys: "Drag a title in the preview", does: "Move it up or down (snaps back onto its line)" },
    { keys: "Drag a media file onto a track", does: "Add it there (snaps to the playhead and clip edges); drop on a folder to file it" },
    { keys: "Drop files from your computer", does: "On a track: upload and add them there, one after another; on the media panel: just upload" },
    { keys: "Ctrl + A", does: "Select every clip" },
    { keys: "Esc", does: "Clear the selection" },
  ] },
  { title: "Clipboard and history", items: [
    { keys: "Ctrl + C  Ctrl + V", does: "Copy / paste the selected clip(s) at the playhead (also into another project or tab of this workspace)" },
    { keys: "Ctrl + Z", does: "Undo" },
    { keys: "Ctrl + Y  or  Ctrl + Shift + Z", does: "Redo" },
    { keys: "Ctrl + S", does: "Save now" },
    { keys: "Ctrl + F", does: "Find & replace in titles (in the Find box: Enter goes to the next matching title, Esc closes)" },
    { keys: "?", does: "Show or hide this list" },
  ] },
];
