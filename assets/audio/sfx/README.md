# Sound effects

Search and download CC0 or CC BY audio with the Openverse helper. For automatic placement, download with a timeline start time, for example:

    python scripts/fetch_openverse_audio.py download ASSET_ID --kind sfx --start 8.5 --gain 0.18 --confirm-license

The helper records creator, source URL, license, and attribution in sfx_config.json. Review the timeline positions and gains before delivery.
