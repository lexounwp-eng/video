# Free audio sourcing

The project uses the Openverse audio API to search and download individual music tracks and sound effects. The downloader accepts only **CC0** and **CC BY** results; it excludes NonCommercial, NoDerivatives, and ShareAlike licenses from its automated workflow.

Openverse does not verify the license information for each work. Always open the original source page and confirm the license and permitted use before downloading. CC BY works require attribution; the downloader stores the creator, source URL, license URL, and attribution text beside the downloaded file and in the sound-effects configuration.

## Search and download

Search for background music:

\`\`\`powershell
python scripts/fetch_openverse_audio.py search "documentary cinematic ambient music"
\`\`\`

After reviewing the original source page and license, download one selected music track:

\`\`\`powershell
python scripts/fetch_openverse_audio.py download <ASSET_ID> --kind music --select --confirm-license
\`\`\`

The next pipeline run automatically uses the selected track. Only one file may be present in assets/audio/music/selected.

Search for sound effects:

\`\`\`powershell
python scripts/fetch_openverse_audio.py search "industrial machine ambience"
\`\`\`

Download a sound effect and place it at a timeline position:

\`\`\`powershell
python scripts/fetch_openverse_audio.py download <ASSET_ID> --kind sfx --start 8.5 --gain 0.18 --confirm-license
\`\`\`

This appends the sound effect and its attribution details to assets/audio/sfx/sfx_config.json. Edit that file to change timing or gain. The mix stage runs automatically during run_pipeline.py.

## Mixing behavior

- Original camera audio remains the primary track.
- Background music defaults to a low level and is ducked under source audio.
- Music fades in and out at the beginning and end.
- Sound effects are placed at their configured start times.
- The final mix is limited to prevent digital clipping, then normalized by the render stage.
- Downloaded audio and generated mixes remain local and are excluded from Git.

Openverse API: https://api.openverse.org/v1/
