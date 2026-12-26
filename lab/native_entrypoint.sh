#!/bin/bash
set -euo pipefail
# Private disposable native smoke; no published ports, no production folders.
cd /ql
exec ./run_server_x64_minqlx.sh \
 +set net_ip 127.0.0.1 +set net_port 27970 +set fs_homepath /ql/home \
 +set sv_master 0 +set sv_serverType 2 +set sv_hibernate 0 +set sv_idleExit 0 \
 +set sv_maxclients 2 +set g_maxclients 2 +set sv_fps 40 \
 +set qlx_plugins "lab_duel" +set qlx_pluginsPath /ql/minqlx-plugins \
 +set qlx_database none +set bot_enable 1 +set g_spawnItemPowerup 0 \
 +set zmq_stats_enable 0 +set zmq_rcon_enable 0 +set sv_mapPoolFile mappool_bobby_lg.txt \
 +map thunderstruck lg_vamp_bobby
