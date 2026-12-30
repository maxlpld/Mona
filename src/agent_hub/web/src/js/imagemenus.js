// 0.32.1: every command of the picture editor, in the menus of a paint program and of a vector drawing program —
// Picture, Edit, Select, View, Image, Layer, Colours, Filters, Shapes, Path, Text, Tools, Mona — shown as a menu bar
// whose menus open as panels (sections side by side, icons, shortcuts), with a search over all of them (the / key).
// The same list is what Mona runs (image_run): each command takes optional parameters, and opens its dialog when it
// is run by hand without them.
import { h, icon, clear } from './ui.js';
import { ADJUSTMENTS, FILTERS } from './imagetools.js';
import { MORE_ADJUSTMENTS, MORE_FILTERS } from './imagefx.js';

export const ALL_ADJUSTMENTS = [...ADJUSTMENTS.map((a) => [...a, a[4] || 'Colours']), ...MORE_ADJUSTMENTS];
export const ALL_FILTERS = [...FILTERS.map((f) => [...f, { blur: 'Filters › Blur', sharpen: 'Filters › Enhance', denoise: 'Filters › Enhance', noise: 'Filters › Noise',
  pixelate: 'Filters › Blur', edges: 'Filters › Edge detect', emboss: 'Filters › Distorts', vignette: 'Filters › Light and shadow', shadow: 'Filters › Light and shadow' }[f[0]] || 'Filters']), ...MORE_FILTERS];
const MOVE_TO = { tocolour: 'Layer › Transparency', invert: 'Colours', auto: 'Colours › Auto', desaturate: 'Colours', sepia: 'Colours', threshold: 'Colours', posterize: 'Colours' };

export const MENUS = ['Picture', 'Edit', 'Select', 'View', 'Image', 'Layer', 'Colours', 'Filters', 'Shapes', 'Path', 'Text', 'Tools', 'Mona'];

// [id, label, menu ('Menu' or 'Menu › Section'), icon, keys, run(ed, params), params (for Mona), when(ed)]
export function commands(ed, TOOLS) {
  const c = [];
  const add = (id, label, menu, ic, keys, run, params = '', when = null) => c.push({ id, label, menu, icon: ic, keys, run, params, when });
  const shapes = (ed2) => ed2.picked.length > 0;
  const two = (ed2) => ed2.picked.length > 1;
  const sel = (ed2) => !!ed2.sel;
  // ---- Picture
  add('save', 'Save now', 'Picture', 'check', 'Ctrl+S', () => ed.flush());
  add('export-png', 'Save a copy as PNG…', 'Picture › Save a copy', 'file-image', '', () => ed.exportAs('png'));
  add('export-jpg', 'Save a copy as JPEG…', 'Picture › Save a copy', 'file-image', '', () => ed.exportAs('jpg'));
  add('export-webp', 'Save a copy as WebP…', 'Picture › Save a copy', 'file-image', '', () => ed.exportAs('webp'));
  add('export-svg', 'Save a copy as SVG (shapes stay shapes)…', 'Picture › Save a copy', 'file-image', '', () => ed.exportAs('svg'));
  add('as-new', 'Duplicate as a new picture', 'Picture › Save a copy', 'copy', '', () => ed.duplicatePicture());
  add('history', 'Version history…', 'Picture', 'history', 'Ctrl+H', () => ed.showPanel('history'));
  add('revert', 'Back to the original file…', 'Picture', 'history', '', () => ed.revert(), '', (e) => e.info.has_original);
  add('properties', 'Properties (size, format, resolution)…', 'Picture', 'info', '', () => ed.propertiesDialog());
  add('close', 'Close', 'Picture', 'close', 'Esc', () => ed.o.close && ed.o.close(), '', (e) => !!e.o.close);
  // ---- Edit
  add('undo', 'Undo', 'Edit', 'undo', 'Ctrl+Z', () => ed.undo());
  add('redo', 'Redo', 'Edit', 'redo', 'Ctrl+Shift+Z', () => ed.redo());
  add('cut', 'Cut', 'Edit › Clipboard', 'scissors', 'Ctrl+X', () => ed.copySelection(true));
  add('copy', 'Copy', 'Edit › Clipboard', 'copy', 'Ctrl+C', () => ed.copySelection());
  add('copy-merged', 'Copy merged (every layer)', 'Edit › Clipboard', 'copy', 'Ctrl+Shift+C', () => ed.copyMerged());
  add('paste', 'Paste as a new layer', 'Edit › Clipboard', 'paste', 'Ctrl+V', () => ed.pasteInternal());
  add('clear', 'Clear (delete what is selected)', 'Edit', 'trash', 'Delete', () => ed.clearSelection());
  add('fill-fg', 'Fill with the foreground colour', 'Edit › Fill', 'bucket', 'Ctrl+,', (p) => ed.fillSelection(p.colour || ed.fg), 'colour');
  add('fill-bg', 'Fill with the background colour', 'Edit › Fill', 'bucket', 'Ctrl+.', () => ed.fillSelection(ed.bg));
  add('stroke-sel', 'Stroke the selection (outline it)…', 'Edit › Fill', 'pen', '', (p) => ed.strokeSelection(p), 'width, colour', sel);
  add('heal-sel', 'Heal what is selected (make it disappear)', 'Edit › Fill', 'heal', '', () => ed.healSelection(), '', sel);
  add('swap', 'Swap the colours', 'Edit › Colours', 'refresh', 'X', () => ed.swapColours());
  add('default-colours', 'Default colours (black and white)', 'Edit › Colours', 'palette', 'D', () => { ed.fg = '#000000'; ed.bg = '#ffffff'; ed.paintWell(); });
  // ---- Select
  add('select-all', 'All', 'Select', 'select-rect', 'Ctrl+A', () => ed.selectAll());
  add('select-none', 'None', 'Select', 'close', 'Ctrl+Shift+A', () => ed.selectNone());
  add('select-invert', 'Invert', 'Select', 'refresh', 'Ctrl+I', () => ed.selectInvert());
  add('select-box', 'Rectangle (by numbers)', 'Select › Shape', 'select-rect', '', (p) => ed.selectBy(p), 'box [x0,y0,x1,y1] | ellipse | polygon [[x,y]…], mode');
  add('select-colour', 'By colour (pick it on the picture)', 'Select › Shape', 'palette', 'Shift+O', () => ed.setTool('by-colour'));
  add('select-alpha', 'From the transparency (alpha to selection)', 'Select › Shape', 'layers', '', () => ed.alphaToSelection());
  add('select-mask', 'From the layer mask', 'Select › Shape', 'layers', '', () => ed.maskToSelection(), '', (e) => !!(e.layer() || {}).mask);
  add('select-grow', 'Grow…', 'Select › Change', 'plus', '', (p) => ed.selectGrow(p.px ?? 5), 'px', sel);
  add('select-shrink', 'Shrink…', 'Select › Change', 'minus', '', (p) => ed.selectGrow(-(p.px ?? 5)), 'px', sel);
  add('select-feather', 'Feather (soft edge)…', 'Select › Change', 'droplet', '', (p) => ed.selectFeather(p.px ?? 6), 'px', sel);
  add('select-sharpen', 'Sharpen (hard edge)', 'Select › Change', 'focus', '', () => ed.selectSharpen(), '', sel);
  add('select-border', 'Border…', 'Select › Change', 'select-rect', '', (p) => ed.selectBorder(p.px ?? 6), 'px', sel);
  add('select-holes', 'Remove the holes', 'Select › Change', 'select-rect', '', () => ed.selectRemoveHoles(), '', sel);
  add('select-path', 'To a shape (path)', 'Select › Change', 'bezier', '', () => ed.selectionToPath(), '', sel);
  // ---- View
  add('zoom-in', 'Zoom in', 'View › Zoom', 'zoom-in', '+', () => ed.zoomAt(ed.z * 1.25));
  add('zoom-out', 'Zoom out', 'View › Zoom', 'zoom-out', '-', () => ed.zoomAt(ed.z / 1.25));
  add('zoom-fit', 'Fit in the window', 'View › Zoom', 'fit', '0', () => ed.fit());
  add('zoom-100', '100 % (1:1)', 'View › Zoom', 'zoom-in', '1', () => ed.zoomAt(1));
  add('zoom-200', '200 %', 'View › Zoom', 'zoom-in', '2', () => ed.zoomAt(2));
  add('zoom-sel', 'Zoom to the selection', 'View › Zoom', 'focus', '', () => ed.zoomToSelection(), '', (e) => !!e.sel || e.picked.length > 0);
  add('grid', 'Show the grid', 'View › Grid and guides', 'grid', "Ctrl+'", () => ed.toggleView('grid'));
  add('snap-grid', 'Snap to the grid', 'View › Grid and guides', 'magnet', '', () => ed.toggleView('snapGrid'));
  add('grid-size', 'Grid spacing…', 'View › Grid and guides', 'grid', '', (p) => ed.gridDialog(p), 'size');
  add('guide-h', 'New horizontal guide…', 'View › Grid and guides', 'minus', '', (p) => ed.addGuide('h', p.at), 'at (px)');
  add('guide-v', 'New vertical guide…', 'View › Grid and guides', 'minus', '', (p) => ed.addGuide('v', p.at), 'at (px)');
  add('guides-centre', 'Guides through the centre', 'View › Grid and guides', 'focus', '', () => { ed.addGuide('h', ed.H / 2); ed.addGuide('v', ed.W / 2); });
  add('guides-clear', 'Remove the guides', 'View › Grid and guides', 'trash', '', () => ed.clearGuides());
  add('snap-guides', 'Snap to the guides', 'View › Grid and guides', 'magnet', '', () => ed.toggleView('snapGuides'));
  add('show-sketch', 'Show the sketches for Mona', 'View', 'marker', '', () => ed.setSketches(!ed.layers.some((l) => l.kind === 'sketch' && l.visible)));
  add('show-ants', 'Show the selection outline', 'View', 'select-rect', 'Ctrl+T', () => ed.toggleView('hideAnts'));
  add('panels', 'Panels (layers, colours, history, Mona)', 'View', 'sidebar', 'Tab', () => ed.toggleSide());
  // ---- Image
  add('canvas-size', 'Canvas size…', 'Image › Size', 'canvas-size', '', (p) => (p.width ? ed.canvasSize(p.width, p.height || ed.H, p.ax ?? 0.5, p.ay ?? 0.5) : ed.sizeDialog(true)), 'width, height, ax, ay');
  add('scale-image', 'Scale the picture…', 'Image › Size', 'compress', '', (p) => (p.width || p.height ? ed.scaleImage(p.width || Math.round(ed.W * p.height / ed.H), p.height || Math.round(ed.H * p.width / ed.W)) : ed.sizeDialog(false)), 'width, height');
  add('resolution', 'Print size and resolution…', 'Image › Size', 'ruler', '', (p) => ed.resolutionDialog(p), 'dpi');
  add('crop-sel', 'Crop to the selection', 'Image › Crop', 'crop', '', () => ed.cropToSelection(), '', sel);
  add('crop-box', 'Crop (by numbers)', 'Image › Crop', 'crop', '', (p) => ed.crop(p.box), 'box [x0,y0,x1,y1]');
  add('crop-content', 'Crop to the content (trim)', 'Image › Crop', 'crop', '', () => ed.trim());
  add('crop-colour', 'Crop the border colour away', 'Image › Crop', 'crop', '', () => ed.trimColour());
  add('rot-90', 'Rotate 90° clockwise', 'Image › Rotate and flip', 'rotate', '', () => ed.rotate(90));
  add('rot-270', 'Rotate 90° anticlockwise', 'Image › Rotate and flip', 'rotate', '', () => ed.rotate(270));
  add('rot-180', 'Rotate 180°', 'Image › Rotate and flip', 'rotate', '', () => ed.rotate(180));
  add('rot-free', 'Rotate by an angle…', 'Image › Rotate and flip', 'rotate', '', (p) => ed.rotateFree(p.angle), 'angle (degrees, clockwise)');
  add('straighten', 'Straighten (draw along what should be level)', 'Image › Rotate and flip', 'measure', '', () => ed.setTool('measure'));
  add('flip-h', 'Flip horizontally', 'Image › Rotate and flip', 'flip-h', '', () => ed.flip(true));
  add('flip-v', 'Flip vertically', 'Image › Rotate and flip', 'flip-v', '', () => ed.flip(false));
  add('grayscale-mode', 'Grey (mode)', 'Image › Mode', 'adjust', '', () => ed.applyAdjust('desaturate', { amount: 100, red: 30, green: 59, blue: 11 }, 'all'));
  add('flatten', 'Flatten (one layer)', 'Image › Layers', 'layers', '', () => ed.flatten());
  add('merge-visible', 'Merge the visible layers', 'Image › Layers', 'merge', 'Ctrl+M', () => ed.mergeVisible());
  // ---- Layer
  add('layer-new', 'New pixel layer', 'Layer › New', 'plus', 'Ctrl+Shift+N', (p) => ed.newLayer('raster', p), 'name, fill');
  add('layer-new-shapes', 'New shapes layer', 'Layer › New', 'plus', '', (p) => ed.newLayer('vector', p), 'name');
  add('layer-from-visible', 'New from what is visible', 'Layer › New', 'image', '', () => ed.layerFromVisible());
  add('layer-from-file', 'Picture from a file as a layer…', 'Layer › New', 'image', '', () => ed.pickPictureLayer());
  add('layer-dup', 'Duplicate', 'Layer', 'copy', 'Ctrl+Shift+D', () => ed.duplicateLayer(ed.layer()));
  add('layer-merge', 'Merge down', 'Layer', 'merge', '', () => ed.mergeDown(ed.layer()));
  add('layer-delete', 'Delete', 'Layer', 'trash', '', () => ed.deleteLayer(ed.layer()), '', (e) => e.layers.length > 1);
  add('layer-raster', 'To pixels (rasterize)', 'Layer', 'image', '', () => ed.rasterize(ed.layer()), '', (e) => (e.layer() || {}).kind !== 'raster');
  add('layer-lock', 'Lock or unlock', 'Layer', 'lock', '', () => ed.toggleLock(ed.layer()));
  add('layer-hide', 'Hide or show', 'Layer', 'eye', '', () => ed.toggleVisible(ed.layer()));
  add('layer-rename', 'Rename…', 'Layer', 'rename', '', (p) => ed.renameLayer(ed.layer(), p.name), 'name');
  add('layer-opacity', 'Opacity…', 'Layer', 'adjust', '', (p) => ed.layerOpacity(p.opacity), 'opacity 0..1');
  add('layer-blend', 'Blend mode…', 'Layer', 'layers', '', (p) => ed.layerBlend(p.mode), 'mode');
  add('stack-top', 'To the top', 'Layer › Order', 'front', 'Shift+Ctrl+Home', () => ed.stack('top'));
  add('stack-up', 'Raise', 'Layer › Order', 'forward', 'Shift+PageUp', () => ed.stack('up'));
  add('stack-down', 'Lower', 'Layer › Order', 'backward', 'Shift+PageDown', () => ed.stack('down'));
  add('stack-bottom', 'To the bottom', 'Layer › Order', 'back-layer', 'Shift+Ctrl+End', () => ed.stack('bottom'));
  add('stack-reverse', 'Reverse the order', 'Layer › Order', 'refresh', '', () => ed.stack('reverse'));
  add('mask-white', 'Add a mask (all visible)', 'Layer › Mask', 'layers', '', () => ed.addMask('white'), '', (e) => (e.layer() || {}).kind === 'raster' && !(e.layer() || {}).mask);
  add('mask-black', 'Add a mask (all hidden)', 'Layer › Mask', 'layers', '', () => ed.addMask('black'), '', (e) => (e.layer() || {}).kind === 'raster' && !(e.layer() || {}).mask);
  add('mask-sel', 'Add a mask from the selection', 'Layer › Mask', 'layers', '', () => ed.addMask('selection'), '', (e) => !!e.sel && (e.layer() || {}).kind === 'raster');
  add('mask-alpha', 'Add a mask from the transparency', 'Layer › Mask', 'layers', '', () => ed.addMask('alpha'), '', (e) => (e.layer() || {}).kind === 'raster' && !(e.layer() || {}).mask);
  add('mask-edit', 'Paint on the mask (black hides, white shows)', 'Layer › Mask', 'brush', '', () => ed.toggleMaskEdit(), '', (e) => !!(e.layer() || {}).mask);
  add('mask-invert', 'Invert the mask', 'Layer › Mask', 'refresh', '', () => ed.invertMask(), '', (e) => !!(e.layer() || {}).mask);
  add('mask-apply', 'Apply the mask', 'Layer › Mask', 'check', '', () => ed.applyMask(), '', (e) => !!(e.layer() || {}).mask);
  add('mask-delete', 'Delete the mask', 'Layer › Mask', 'trash', '', () => ed.deleteMask(), '', (e) => !!(e.layer() || {}).mask);
  add('alpha-sel', 'Transparency to selection', 'Layer › Transparency', 'select-rect', '', () => ed.alphaToSelection());
  add('layer-flip-h', 'Flip the layer horizontally', 'Layer › Transform', 'flip-h', '', () => ed.transformLayer({ flipH: true }));
  add('layer-flip-v', 'Flip the layer vertically', 'Layer › Transform', 'flip-v', '', () => ed.transformLayer({ flipV: true }));
  add('layer-transform', 'Transform (scale, rotate, skew)…', 'Layer › Transform', 'rotate', 'Shift+T', (p) => (Object.keys(p).length ? ed.transformLayer(p) : ed.transformDialog()), 'scale, angle, skewX, skewY, dx, dy, flipH, flipV');
  add('layer-offset', 'Offset (wrap around)…', 'Layer › Transform', 'move', 'Shift+Ctrl+O', (p) => ed.offsetLayer(p), 'dx, dy');
  add('perspective', 'Perspective (drag the four corners)', 'Layer › Transform', 'view-iso', 'Shift+P', () => ed.setTool('perspective'));
  add('layer-crop-sel', 'Crop the layer to the selection', 'Layer › Transform', 'crop', '', () => ed.cropLayerToSelection(), '', sel);
  // ---- Colours, Filters: every adjustment and filter
  for (const a of ALL_ADJUSTMENTS) {
    const menu = MOVE_TO[a[0]] || a[4] || 'Colours';
    add('colour-' + a[0], a[1] + (a[2].length ? '…' : ''), menu, 'adjust', a[0] === 'levels' ? 'Ctrl+L' : a[0] === 'curves' ? 'Ctrl+K' : '', (p) => ed.runSpec('adjust', a, p), a[2].map((x) => x[0]).join(', '));
  }
  add('histogram', 'Histogram…', 'Colours › Info', 'chart', '', () => ed.histogramDialog());
  for (const f of ALL_FILTERS) add('filter-' + f[0], f[1] + (f[2].length ? '…' : ''), f[4], 'filters', '', (p) => ed.runSpec('filter', f, p), f[2].map((x) => x[0]).join(', '));
  add('filter-repeat', 'Repeat the last filter', 'Filters', 'refresh', 'Ctrl+F', () => ed.repeatFilter(), '', (e) => !!e.lastSpec);
  // ---- Shapes (objects)
  add('shapes-all', 'Select every shape of the layer', 'Shapes', 'focus', '', () => ed.pickAll());
  add('shapes-group', 'Group', 'Shapes › Arrange', 'group', 'Ctrl+G', () => ed.group(), '', two);
  add('shapes-ungroup', 'Ungroup', 'Shapes › Arrange', 'ungroup', 'Ctrl+Shift+G', () => ed.ungroup(), '', shapes);
  add('shapes-top', 'Raise to the top', 'Shapes › Arrange', 'front', 'Home', () => ed.order('top'), '', shapes);
  add('shapes-up', 'Raise', 'Shapes › Arrange', 'forward', 'PageUp', () => ed.order('up'), '', shapes);
  add('shapes-down', 'Lower', 'Shapes › Arrange', 'backward', 'PageDown', () => ed.order('down'), '', shapes);
  add('shapes-bottom', 'Lower to the bottom', 'Shapes › Arrange', 'back-layer', 'End', () => ed.order('bottom'), '', shapes);
  add('shapes-grid', 'Arrange in a grid…', 'Shapes › Arrange', 'grid', '', (p) => ed.arrangeGrid(p), 'columns, gap', two);
  for (const [k, l, ic] of [['left', 'Align the left edges', 'align-left'], ['center', 'Centre across', 'align-center'], ['right', 'Align the right edges', 'align-right'],
    ['top', 'Align the top edges', 'align-top'], ['middle', 'Centre up and down', 'align-middle'], ['bottom', 'Align the bottom edges', 'align-bottom'],
    ['dist-h', 'Distribute across', 'distribute'], ['dist-v', 'Distribute up and down', 'distribute']]) add('align-' + k, l, 'Shapes › Align and distribute', ic, '', () => ed.align(k), '', shapes);
  add('shapes-transform', 'Transform (move, scale, rotate, skew)…', 'Shapes › Transform', 'rotate', 'Shift+Ctrl+M', (p) => (Object.keys(p).length ? ed.transformShapes(p) : ed.shapeTransformDialog()), 'dx, dy, scale, scaleX, scaleY, angle, skewX, skewY', shapes);
  add('shapes-flip-h', 'Flip horizontally', 'Shapes › Transform', 'flip-h', 'H', () => ed.flipObjects(true), '', shapes);
  add('shapes-flip-v', 'Flip vertically', 'Shapes › Transform', 'flip-v', 'Shift+V', () => ed.flipObjects(false), '', shapes);
  add('shapes-rot-90', 'Rotate 90° clockwise', 'Shapes › Transform', 'rotate', '', () => ed.transformShapes({ angle: 90 }), '', shapes);
  add('shapes-rot-270', 'Rotate 90° anticlockwise', 'Shapes › Transform', 'rotate', '', () => ed.transformShapes({ angle: -90 }), '', shapes);
  add('shapes-dup', 'Duplicate', 'Shapes › Edit', 'copy', 'Ctrl+D', () => ed.duplicateObjects(), '', shapes);
  add('shapes-delete', 'Delete', 'Shapes › Edit', 'trash', 'Delete', () => ed.deleteObjects(), '', shapes);
  add('shapes-hide', 'Hide', 'Shapes › Edit', 'eye-off', '', () => ed.hideShapes(true), '', shapes);
  add('shapes-unhide', 'Show every hidden shape', 'Shapes › Edit', 'eye', '', () => ed.hideShapes(false));
  add('shapes-lock', 'Lock (cannot be picked)', 'Shapes › Edit', 'lock', '', () => ed.lockShapes(true), '', shapes);
  add('shapes-unlock', 'Unlock every shape', 'Shapes › Edit', 'unlock', '', () => ed.lockShapes(false));
  add('shapes-style', 'Fill and line…', 'Shapes › Style', 'palette', 'Shift+Ctrl+F', (p) => ed.styleShapes(p), 'fill, stroke, width, dash, opacity, linecap, linejoin', shapes);
  add('shapes-grad-lin', 'Fill with a linear gradient', 'Shapes › Style', 'gradient', '', (p) => ed.gradientFill('linear', p), 'from, to, angle', shapes);
  add('shapes-grad-rad', 'Fill with a radial gradient', 'Shapes › Style', 'gradient', '', (p) => ed.gradientFill('radial', p), 'from, to', shapes);
  add('marker-end', 'Arrow head at the end', 'Shapes › Style', 'arrow-right', '', () => ed.markers('end'), '', shapes);
  add('marker-start', 'Arrow head at the start', 'Shapes › Style', 'arrow-left', '', () => ed.markers('start'), '', shapes);
  add('marker-both', 'Arrow heads at both ends', 'Shapes › Style', 'arrow-right', '', () => ed.markers('both'), '', shapes);
  add('marker-none', 'No arrow heads', 'Shapes › Style', 'minus', '', () => ed.markers('none'), '', shapes);
  add('fx-blur', 'Blur…', 'Shapes › Effects', 'droplet', '', (p) => ed.shapeEffect('blur', p), 'radius', shapes);
  add('fx-shadow', 'Drop shadow…', 'Shapes › Effects', 'filters', '', (p) => ed.shapeEffect('shadow', p), 'dx, dy, radius, colour, opacity', shapes);
  add('fx-glow', 'Glow…', 'Shapes › Effects', 'dodge', '', (p) => ed.shapeEffect('glow', p), 'radius, colour', shapes);
  add('fx-none', 'Remove the effects', 'Shapes › Effects', 'close', '', () => ed.shapeEffect('none'), '', shapes);
  add('clip-set', 'Clip (the top shape cuts the others)', 'Shapes › Clip and mask', 'crop', '', () => ed.clipShapes('clip'), '', two);
  add('mask-set', 'Mask (the top shape, its lightness)', 'Shapes › Clip and mask', 'layers', '', () => ed.clipShapes('mask'), '', two);
  add('clip-release', 'Release the clip or the mask', 'Shapes › Clip and mask', 'ungroup', '', () => ed.releaseClip(), '', shapes);
  add('shapes-raster', 'To pixels (on the pixel layer below)', 'Shapes › Edit', 'image', '', () => ed.shapesToPixels(), '', shapes);
  // ---- Path
  add('to-path', 'Object to path', 'Path › Convert', 'nodes', 'Shift+Ctrl+C', () => ed.toPath(), '', shapes);
  add('stroke-to-path', 'Stroke to path', 'Path › Convert', 'nodes', 'Ctrl+Alt+C', () => ed.pathOp('stroke'), '', shapes);
  add('path-union', 'Union', 'Path › Combine', 'merge', 'Ctrl++', () => ed.pathOp('union'), '', two);
  add('path-difference', 'Difference (the bottom less the top)', 'Path › Combine', 'minus', 'Ctrl+-', () => ed.pathOp('difference'), '', two);
  add('path-intersection', 'Intersection', 'Path › Combine', 'focus', 'Ctrl+*', () => ed.pathOp('intersection'), '', two);
  add('path-exclusion', 'Exclusion', 'Path › Combine', 'refresh', 'Ctrl+^', () => ed.pathOp('exclusion'), '', two);
  add('path-division', 'Division (cut the bottom by the top)', 'Path › Combine', 'scissors', 'Ctrl+/', () => ed.pathOp('division'), '', two);
  add('path-combine', 'Combine (one path)', 'Path › Combine', 'group', 'Ctrl+K', () => ed.pathOp('combine'), '', two);
  add('path-break', 'Break apart', 'Path › Combine', 'ungroup', 'Shift+Ctrl+K', () => ed.pathOp('break'), '', shapes);
  add('path-outset', 'Outset (grow)…', 'Path › Change', 'plus', 'Ctrl+)', (p) => ed.pathOp('outset', p), 'distance', shapes);
  add('path-inset', 'Inset (shrink)…', 'Path › Change', 'minus', 'Ctrl+(', (p) => ed.pathOp('inset', p), 'distance', shapes);
  add('path-simplify', 'Simplify', 'Path › Change', 'nodes', 'Ctrl+L', () => ed.pathOp('simplify'), '', shapes);
  add('path-reverse', 'Reverse the direction', 'Path › Change', 'refresh', '', () => ed.pathOp('reverse'), '', shapes);
  // ---- Text
  add('text-new', 'Write text (the Text tool)', 'Text', 'text', 'T', () => ed.setTool('text'));
  add('text-add', 'Text (by numbers)', 'Text', 'text', '', (p) => ed.addTextAt(p), 'text, x, y, size, colour, font, bold, italic, anchor');
  add('text-bold', 'Bold', 'Text › Style', 'bold', 'Ctrl+B', () => ed.textStyle('bold'));
  add('text-italic', 'Italic', 'Text › Style', 'italic', 'Ctrl+I', () => ed.textStyle('italic'));
  add('text-bigger', 'Larger', 'Text › Style', 'plus', 'Ctrl+>', () => ed.textStyle('bigger'));
  add('text-smaller', 'Smaller', 'Text › Style', 'minus', 'Ctrl+<', () => ed.textStyle('smaller'));
  add('text-left', 'Align left', 'Text › Style', 'align-left', '', () => ed.textStyle('start'));
  add('text-centre', 'Centre', 'Text › Style', 'align-center', '', () => ed.textStyle('middle'));
  add('text-right', 'Align right', 'Text › Style', 'align-right', '', () => ed.textStyle('end'));
  add('text-on-path', 'Put the text on the path', 'Text › Path', 'bezier', '', () => ed.textOnPath(), '', two);
  add('text-off-path', 'Remove the text from its path', 'Text › Path', 'text', '', () => ed.textOffPath(), '', shapes);
  add('formula', 'Formula (LaTeX)…', 'Text', 'sigma', '', (p) => ed.formula(p.latex), 'latex');
  // ---- Tools
  for (const t of TOOLS) add('tool-' + t[0], t[1], 'Tools › ' + ({ view: 'View', select: 'Select', transform: 'Transform', paint: 'Paint', retouch: 'Retouch', vector: 'Shapes', mona: 'Mona' }[t[3]] || 'Tools'), t[2], t[5], () => ed.setTool(t[0]));
  // ---- Mona
  add('mona-ask', 'Ask Mona…', 'Mona', 'ai', '', () => ed.showMona(), '', (e) => !e.o.attach);
  for (const [id, l] of [['mona-sketch', 'Do what I sketched, properly'], ['mona-bg', 'Remove the background'], ['mona-clean', 'Clean it up for a publication'], ['mona-text', 'Make the text and lines sharper and larger']]) {
    add(id, l, 'Mona › Ask her', 'ai', '', () => ed.ask(l + (id === 'mona-sketch' ? ', and remove my sketches' : '')), '', (e) => !e.o.attach);
  }
  add('sketch-hide', 'Hide the sketches', 'Mona › Sketches', 'eye-off', '', () => ed.setSketches(false));
  add('sketch-clear', 'Clear the sketches', 'Mona › Sketches', 'trash', '', () => ed.clearSketches());
  return c;
}

// ---- the menu bar
export function menubar(ed) {
  const bar = h('nav', { class: 'ie-menubar', 'aria-label': 'Menus' });
  const search = h('button', { type: 'button', class: 'ie-search-btn', title: 'Search every tool (/)', onclick: () => palette(ed) }, icon('search'), h('span', {}, 'Search every tool'), h('kbd', {}, '/'));
  let open = null;
  const close = () => { ed.menuOpen = false; if (open) { open.panel.remove(); open.btn.classList.remove('on'); open = null; document.removeEventListener('pointerdown', outside, true); } };
  const outside = (e) => { if (open && !open.panel.contains(e.target) && !bar.contains(e.target)) close(); };
  const show = (name, btn) => {
    if (open && open.name === name) { close(); return; }
    close();
    const panel = menuPanel(ed, name, close);
    const r = btn.getBoundingClientRect(), host = ed.root.getBoundingClientRect();
    panel.style.left = Math.max(4, Math.min(r.left - host.left, host.width - 20 - Math.min(760, host.width - 8))) + 'px';
    panel.style.top = (r.bottom - host.top + 2) + 'px';
    ed.root.append(panel);
    btn.classList.add('on');
    open = { name, panel, btn };
    ed.menuOpen = true;
    document.addEventListener('pointerdown', outside, true);
  };
  for (const name of MENUS) {
    if (name === 'Mona' && ed.o.attach) continue;
    const btn = h('button', { type: 'button', class: 'ie-menu', 'aria-haspopup': 'true', onclick: (e) => show(name, e.currentTarget),
      onpointerenter: (e) => { if (open && open.name !== name) show(name, e.currentTarget); } }, name);
    bar.append(btn);
  }
  bar.append(h('span', { class: 'spacer' }), search);
  ed.closeMenus = close;
  return bar;
}

function menuPanel(ed, name, close) {
  const all = ed.commandList().filter((c) => c.menu === name || c.menu.startsWith(name + ' › '));
  const sections = new Map();
  for (const c of all) { const s = c.menu.includes(' › ') ? c.menu.split(' › ')[1] : ''; if (!sections.has(s)) sections.set(s, []); sections.get(s).push(c); }
  const cols = [...sections.entries()].map(([sec, items]) => h('div', { class: 'ie-mp-col' }, sec ? h('div', { class: 'ie-mp-head' }, sec) : null,
    items.map((c) => {
      const ok = !c.when || c.when(ed);
      return h('button', { type: 'button', class: 'ie-mp-item', disabled: !ok, title: c.label, onclick: () => { close(); ed.runCommand(c.id, {}, true); } },
        icon(c.icon || 'dot'), h('span', { class: 'ie-mp-label' }, c.label), c.keys ? h('kbd', {}, c.keys) : null);
    })));
  return h('div', { class: 'ie-menupanel', role: 'menu', 'aria-label': name, onkeydown: (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } } }, cols);
}

// ---- the search over every command
export function palette(ed) {
  if (ed.closeMenus) ed.closeMenus();
  const input = h('input', { type: 'search', class: 'ie-pal-input', placeholder: 'Search every tool, filter, command… (e.g. blur, union, mask, crop)', 'aria-label': 'Search every tool' });
  const list = h('div', { class: 'ie-pal-list', role: 'listbox' });
  let index = 0, found = [];
  const run = (c) => { box.remove(); ed.runCommand(c.id, {}, true); };
  const draw = () => {
    const q = input.value.trim().toLowerCase();
    const words = q.split(/\s+/).filter(Boolean);
    found = ed.commandList().filter((c) => words.every((w) => (c.label + ' ' + c.menu + ' ' + c.id).toLowerCase().includes(w))).slice(0, 60);
    index = Math.min(index, Math.max(0, found.length - 1));
    clear(list);
    found.forEach((c, i) => {
      const ok = !c.when || c.when(ed);
      list.append(h('button', { type: 'button', class: 'ie-pal-item' + (i === index ? ' on' : ''), disabled: !ok, role: 'option', onclick: () => run(c) },
        icon(c.icon || 'dot'), h('span', { class: 'ie-pal-label' }, c.label), h('span', { class: 'muted small-text' }, c.menu.replace(' › ', ' › ')), c.keys ? h('kbd', {}, c.keys) : null));
    });
    if (!found.length) list.append(h('p', { class: 'muted pad' }, 'Nothing has this name.'));
  };
  input.addEventListener('input', () => { index = 0; draw(); });
  input.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'ArrowDown') { index = Math.min(found.length - 1, index + 1); draw(); e.preventDefault(); }
    else if (e.key === 'ArrowUp') { index = Math.max(0, index - 1); draw(); e.preventDefault(); }
    else if (e.key === 'Enter' && found[index]) { e.preventDefault(); run(found[index]); }
    else if (e.key === 'Escape') { e.preventDefault(); box.remove(); ed.viewport.focus(); }
  });
  const box = h('div', { class: 'ie-palette', onpointerdown: (e) => { if (e.target === box) box.remove(); } }, h('div', { class: 'ie-pal-card' }, input, list));
  ed.root.append(box);
  draw();
  setTimeout(() => input.focus(), 0);
}
