# Typography

The UI uses bundled IBM Plex assets registered with `QFontDatabase` at launch. IBM Plex Sans
is the interface face; its Medium weight is used for emphasis. IBM Plex Mono is reserved for
technical previews. IBM Plex Sans Condensed SemiBold is included for the wordmark. If font
registration fails, Qt's platform font fallback remains available.

The interface uses a 14-point productive baseline and supports 100%, 110%, and 125% scaling.
Shared sizes are centralized in `src/scarab/ui/themes/typography.py`: 28 px page headings,
20 px section headings, 16 px empty-state headings, a 14 pt body baseline, and 12 px labels.
The wordmark uses a 24 px stylesheet size and the bundled condensed Plex face.
Code-preview size is a persisted preference for future source-preview controls. Font assets
and license details are listed in `THIRD_PARTY_NOTICES.md`.
