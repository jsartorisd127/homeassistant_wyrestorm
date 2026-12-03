# WyreStorm HDMI Matrix integration for Home Assistant

Home Assistant custom integration for the **WyreStorm MX-0404-HDBT-H2A-KIT** 4x4 HDMI matrix.

## Features

- Creates four media-player entities, one for each matrix output.
- Reads the live input-to-output routing with `GET MP all`.
- Selects an HDMI input for an output with `SET SW inX outY`.
- Shares one persistent TCP connection across all four entities.
- Polls routing state every 10 seconds and refreshes state after a route change.

## Installation

1. Copy `custom_components/wyrestormtcp` into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration**.
4. Search for **WyreStorm HDMI Matrix** and enter the matrix IP address.

## Entities and source selection

The integration creates four media-player entities named Output 1 through Output 4. Select **Input 1**, **Input 2**, **Input 3**, or **Input 4** as the source to route that input to the corresponding output.

## Network protocol

- TCP port: `23`
- Command terminator: carriage return only (`CR`, byte `0x0D`)
- Routing query: `GET MP all`
- Route command: `SET SW in3 out4` (example: input 3 to output 4)

The integration parses responses such as `MP in2 out3` as output 3 currently routed from input 2.

## Notes

This integration targets the MX-0404-HDBT-H2A-KIT command syntax confirmed during device testing. It does not control amplifier volume or power; it controls HDMI matrix routing.
