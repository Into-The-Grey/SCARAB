# Carbon adaptations

SCARAB follows Carbon's semantic color, productive typography, spacing, hierarchy, and
interaction principles while using native Qt widgets. Carbon's web-only components are not
reimplemented as a browser UI.

SVG icons are loaded through QtSvg. At runtime the SVG root receives a semantic theme fill;
this is a native rendering adaptation to Carbon's vector icon assets. The interface preserves
native OS menu and window behavior, and uses Qt focus and keyboard mechanisms. These choices
are intentional platform adaptations, not claims of Carbon component parity.
