<div align="center">

![image](../../assets/logo/my_icon_256.png)

<br>

# AhabAssistantLimbusCompany

## FACE THE <font color= #ff0000>S</font><font color= #b40001>I</font><font color= #690001>N</font>,SAVE THE <font color=#ffd700>E</font><font color=#f8da39>.</font><font color=#f1dd72>G</font><font color=#eae0aa>.</font><font color= #e3e3e3>O</font>

---
<br>
<div>
    <a href="https://discord.gg/vUAw98cEVe">
        <img src="https://cdn.simpleicons.org/discord" alt="Discord" width="24" height="24">
    </a>
</div>
<div>
    <img alt="version" src="https://img.shields.io/github/v/release/KIYI671/AhabAssistantLimbusCompany?color=%239c080b&style=flat-square">
    <img alt="download" src="https://img.shields.io/github/downloads/KIYI671/AhabAssistantLimbusCompany/total?style=flat-square&color=4096d8">
</div>
<div>
    <img alt="language" src="https://img.shields.io/badge/Language-Python-blue">
    <img alt="platform" src="https://img.shields.io/badge/platform-Windows-blue?style=flat-square&color=4096d8">
</div>

[简体中文](/README.md) | **English**

Encountering problems? Please check the [FAQ](/assets/doc/en/FAQ_EN.md) before asking questions.

---

This project is the brainchild of a non-computer professional.

It is a third-party project based on image recognition and text recognition technology

A PC assistant for the mobile game Limbus Company

It can help players automatically complete daily tasks, mirror dungeon challenges and other operations, one-click liver
protection

This project aims to help you reduce the repetitive and boring parts of Limbus's gameplay, so that you can better enjoy
the exciting story, performances, and mechanics inside

<br>

</div>

## Function Introduction

- **Automatic Daily**: Automatically swipe experience books, new books, receive daily/weekly rewards, and receive emails
- **LUNACY to physical**: Automatically identify and use LUNACY for physical strength, and automatically synthesize
  enkephalin module (cake)
- **Automatic Mirror Dungeons**: fully automatic Dungeons time
  - Support multi-team rotation and round-robin battles
  - Supports custom team accessories system selection
  - Support mirror dungeon theme pack to automatically identify and filter based on weight
  - Configure intelligent route planning (prioritize event nodes)

- Imitation of MAA style GUI
- Automatic version update
  - Automatically download the latest version
  - Automatically execute update operations
- What You See Is What You Get.
- Supports multi-resolution window execution.
- Supports automatically closing the game or shutting down the computer after the task is completed

### Special Features

- Automatic team selection, there are two modes:
  - Select a team based on get a team name from OCR (the initial team name must be maintained, e.g. [TEAM #1])
  - Select a team based on their serial number
- The Mirror Dungeon automatically selects theme packs based on weights
- Supports running with English (EN) and Chinese Simplified (zh_cn) as the game language
- Customized Mirror Dungeon experience

For custom settings and process acceleration for Mirror Dungeon team composition, please see [AALC Advance Team Setting](/assets/doc/en/Custom_setting_EN.md)

---

## How to download

Click [Releases](https://github.com/KIYI671/AhabAssistantLimbusCompany/releases) and download the file called
【AALC-Vx.x.x】 in the latest version, unzip it and run AALC.exe.

Because of the lack of technical power, I also engaged in GUI and used third-party OCR, so the file size is relatively
large

**Note**: The Release is based on the x86_64 architecture for Windows systems. It currently does not support Arm architecture (such as Apple M-series chips, Raspberry Pi, etc.), RISCV architecture, Mac systems, or Linux systems. If you need to run AALC on unsupported platforms, please refer to the **Run the source code** and **Build guide**. Contributions as a developer to submit PRs for multi-platform adaptation are also welcome. In the future, multi-platform Release version support may be added based on user demand.

---

## Instructions for use

### [A maneuver that even Don Quixote could learn](/assets/doc/en/How_to_use_EN.md)

### Other Notes

During script execution you can use **CTRL+Q** keys to terminate the script process (this may cause problems when the
script is restarted, which can be solved by restarting the script program).

At the same time **ALT+P** can pause the script, **ALT+R** can resume the script

The above shortcuts can all be modified in the **Shortcut Settings** tab within the settings interface.

There is nothing to explain, what you see is what you get.

If you find any problems (except for the team numbering problem below), you can report them
to [Issue](https://github.com/KIYI671/AhabAssistantLimbusCompany/issues).

Of course, you are also welcome to submit [Pull Request](https://github.com/KIYI671/AhabAssistantLimbusCompany/pulls)

### Theme package weight setting

Open Settings → Mirror Dungeon Theme Pack Settings → Theme Pack Weight Configuration to set each theme pack's weight. With custom weights turned on in a team's settings, that team can have its own weights.

Weights are stored in _"theme_pack_list.yaml"_ in the AALC folder (created on first run). You can also edit it with a text editor and restart AALC afterwards:

```yaml
preferred_thresholds: 0 # pick a pack right away once its weight reaches this
unknown_weight: -5 # weight for packs whose name can't be recognized
theme_pack_weights:
  1001: 0 # 被遗忘者们 / The Forgotten
  1108: -5 # 1号线 / Line 1
```

The keys under `theme_pack_weights` are the game's theme pack IDs; the comments give the Chinese and English names. AALC recognizes packs by the full name shown in game, so there's no recognition text to add. Configs from older versions, written by keyword, are converted to this format on startup.

### Running in the background

- This section is currently unsupported for this language.
- **Need to run in the background or have multiple monitors
  try [Remote Local Multi-User Desktop](https://www.bilibili.com/read/cv24286313/)**
- **All related files in the above tutorials: [download link](https://github.com/CHNZYX/asu_version_latest/releases)**
- **Related files can also be obtained by going to the tutorial
  author's [Home - Dynamic Page](https://space.bilibili.com/26715033/dynamic) from the top**.

## Attention

- It is recommended to run with resolutions of 1920 \* 1080 and 2160 \* 1440</br> The screen is less than 1920 * 1080 is
  not tested, it is not recommended to use it at resolutions less than that
- **Please set Material Quality and Render Ratio in Settings-Image to High, Normal FPS and Combat FPS to 60, and
  Post-Processing to Off** to facilitate software recognition. If the performance of the device cannot be met, please
  also try to set the **rendering ratio to high**, otherwise the software may have difficulty in recognizing it.
- The game program will be set to window mode after the script starts, and if there is a behavior of switching to the
  full screen and then exiting in the middle, it is normal behavior, so there is no need to worry
- If you have enabled the performance display feature of Steam or other software, you should try not to obscure the game
  screen, as this may cause problems with the scripting process

---

## Declaration

This software is open source, free of charge, for learning and communication purposes only.

If you encounter merchants use this software to practice on behalf of and charge, may be equipment and time and other
costs, problems and consequences have nothing to do with this software.

The code to get administrator privileges is configured to ensure smooth operation

In addition to checking updates and displaying announcements, the project runs purely offline

Software icon material from the source of network graphics, does not belong to the AGPL v3 agreement open source
content, if any infringement, please contact the author to delete in a timely manner

Some images and audio materials are from [Limbus Company Chinese WIKI](https://limbuscompany.huijiwiki.com/wiki/)
and [Yue Helena](https://yuehailunna.lofter.com/), and are disclosed upon request

Users are required to comply with the rules of use and terms of service of the relevant platform in the process of use.
Due to the use of this software may lead to the game account ban, illegal behavior and all the consequences, the author
is not responsible. Users are responsible for their own behavior and bear all risks that may be brought about by the use
of this software.

---

## Sample Diagrams

(The picture is for reference only, please refer to the example)

### Start screen

![image](/assets/doc/image/README1_en.png)

### The Mirror Dungeon team setup screen

![image](/assets/doc/image/README2_en.png)

---

## Acknowledgements

### Individual acknowledgements

The AALC project could not have been possible without the help of the following open source projects

| projects                              | links                                                                             | introduction                                                                                                                                |
|---------------------------------------|-----------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------|
| LALC                                  | [LixAssistantLimbusCompany](https://github.com/HSLix/LixAssistantLimbusCompany)   | Thanks to the big guy's open source, so I can learn and start my own project by rewriting the big guy's project with step-by-step follow-up |
| OCR Text Recognition                  | [PaddleOCR-json](https://github.com/hiroi-sora/PaddleOCR-json)                    | Without it there would be no auto-recognition of teams, auto-recognition of Mirror Jail theme packs                                         |
| Graphical Interface Component Library | [PyQt-Fluent-Widgets](https://github.com/zhiyiYo/PyQt-Fluent-Widgets)             | Although only used the basic components, not much development potential, but the basic components have made the GUI aesthetics UP           |
| March7thAssistant                     | [March7thAssistant](https://github.com/moesnow/March7thAssistant)                 | Learned quite a bit from the big guy here                                                                                                   |
| BAAS                                  | [blue_archive_auto_script](https://github.com/pur1fying/blue_archive_auto_script) | I learned the simulator-related code from the big guy here                                                                                  |

The file [ChineseFont.ttf](./assets/app/fonts/ChineseFont.ttf) is subsetted from [Sarasa-Gothic](https://github.com/be5invis/Sarasa-Gothic) (Sarasa Gothic SC Bold) under the **SIL Open Font License 1.1** (see [OFL.txt](./assets/app/fonts/OFL.txt)).

### Uniform acknowledgements

All the people who are directly or indirectly involved in the development of this software

Including the people who shared their tutorials on the web.

And the giants who open-sourced their own code!

---

## Contributors

Thanks to the following developers for their outstanding contributions to AALC:

<a href="https://github.com/KIYI671/AhabAssistantLimbusCompany/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=KIYI671/AhabAssistantLimbusCompany" />
</a>

## Future plans

- [ ] Count the number of pass levels after the run.
- [ ] Adapt more window position.
- [ ] Generate excel file or chart for stats during runtime to improve readability.
- [ ] Improve the code function commentation documentation
- [ ] Provides a GUI for theme package configuration
- [ ] Continuously fix bugs
- [ ] ......

---

## Run the source code

If you don't understand it at all, please download and install it through the above method, and you don't have to look
down.

### Using uv (Recommended)

```ps1
# Clone the repository
git clone https://github.com/KIYI671/AhabAssistantLimbusCompany
cd AhabAssistantLimbusCompany
# Download dependencies via uv (uv tool needs to be installed separately)
uv sync --frozen
uv run main.py

# Update
git pull
```

### Using pip (Excludes dev packages)

```ps1
# Clone the repository
git clone https://github.com/KIYI671/AhabAssistantLimbusCompany
cd AhabAssistantLimbusCompany
# Please use a Python binary with version higher than 3.13 (with GIL)
pip install -r requirements.txt
python main.py

# Update
git pull
```

---

## Build guide

- References [build guide](build_guide_EN.md)

---

## Join Us

- Development Participation(Document Under Construction)
- Translation Support: Refer to [Translation Guide](translateGuide.md)

---

## At last

If you found the software helpful, please click Star.

I hope that there will be a big guy to guide or optimize this project, or further improve this project together.

Hopefully, this app will help you reduce the tedious part of playing Limbus and enjoy the wonderful story, performances,
and mechanics inside.
