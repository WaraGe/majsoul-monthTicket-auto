<div align="center">

# majsoul-monthTicket-auto

![image](https://github.com/4n3u/majsoul-monthTicket-auto/assets/167657823/89844790-9a47-40b7-8e65-ed07430f3917)
![image](https://github.com/4n3u/majsoul-monthTicket-auto/assets/167657823/720689fa-7237-4d85-8979-c3e768c7f1d9)

[한국어](README-ko.md) · [日本語](README-ja.md)

Upstream · [日本語](https://github.com/4n3u/majsoul-monthTicket-auto/blob/main/README-ja.md) [한국어](https://github.com/4n3u/majsoul-monthTicket-auto/blob/main/README-ko.md)

This GitHub Actions workflow logs in to Majsoul daily to collect Fortune Charm rewards and work toward the 8bit Riichi BGM attendance achievement.

This project is based on the [mahjong_soul_api](https://github.com/MahjongRepository/mahjong_soul_api).

## Prerequisites

<div align="left">

1. Access Majsoul through a browser.
2. Press `F12` to open developer mode.
3. Navigate to the `Network` tab and search for `login`.
4. Check the payload of the xhr or fetch format login file that appears in the search results.
5. Note down the required `token` and `uid` values.

</div>

## Setup Instructions

<div align="left">

1. Fork this project on GitHub.
2. Navigate to `Settings > Secrets and variables > Actions` in your forked project.
3. Click `New repository secret`.
4. For `Name`, enter `UID`, and for `Secret`, enter the `uid` value noted earlier, then click `Add secret`.
5. Create another Repository secret with `Name` as `TOKEN` and `Secret` as the `token` value noted earlier, then click `Add secret`.
6. Go to `Settings > Actions > General` and set `Workflow permissions` to `Read and write permissions`.
7. The default server location is set to the JP server. If you wish to switch to the EN server, modify the `MS_HOST` value in `main.py` to `https://mahjongsoul.game.yo-star.com/`.
8. The default connection time is set to 6:05 AM KST daily. If you want to change this, modify the `cron` value in `.github/workflows/main.yml`.
9. Go to the `Actions` tab at the top and click the `I understand my workflows, go ahead and enable them` button to activate the workflows.
10. Navigate to the `Login to Majsoul` tab under `Workflows` on the left and click `Enable workflow`.

</div>

## Testing Instructions

<div align="left">

1. Log in to Majsoul through a browser.
2. Click `Run workflow` under the `Actions > Workflows` tab.
3. If it operates correctly, the browser session of Majsoul will be forcibly terminated due to double connection.

</div>

## Caution

<div align="left">

- GitHub Actions can be delayed by up to 30 minutes beyond the scheduled time due to server load on GitHub.
- Be cautious not to disclose your `token` and `uid` to others.
- GitHub Actions will be disabled if there are no repository updates for 60 days. Please click `Enable workflow` in Actions to reactivate it.

</div>
  

![image](https://github.com/4n3u/majsoul-monthTicket-auto/assets/167657823/fa01c1d0-ae9c-4d97-8430-808a2b06c329)

</div>
