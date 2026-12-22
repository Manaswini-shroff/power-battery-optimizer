# Optimization Strategies

Practical strategies for reducing power consumption and extending battery life on Windows devices.

---

## 1. Reducing Unnecessary Wake Sources

Wake sources are the single largest contributor to unexpected battery drain during idle and sleep states.

### Audit Wake Timers

```cmd
powercfg /waketimers
```

Lists all active wake timers. Common offenders include:
- **Windows Update** — Scheduled scan timers
- **Antivirus software** — Background scan scheduling
- **Cloud sync apps** — OneDrive, Dropbox polling

### Check Last Wake Reason

```cmd
powercfg /lastwake
```

Reveals what brought the system out of sleep most recently.

### Mitigations

| Strategy | How |
|----------|-----|
| Disable unnecessary wake timers | Settings > System > Power & battery > Screen and sleep |
| Prevent specific apps from waking | Task Scheduler > find the task > Conditions > uncheck "Wake the computer" |
| Disable Wake on LAN | Device Manager > Network Adapter > Power Management > uncheck "Allow this device to wake the computer" |

---

## 2. Choosing Appropriate Power Plans

Windows power plans control hundreds of settings that collectively determine power behavior.

### Available Plans

| Plan | Best For | Min CPU | Max CPU | Sleep Timeout |
|------|----------|---------|---------|---------------|
| **Power Saver** | Maximum battery life | 5% | 100% | Short |
| **Balanced** | General use (default) | 5% | 100% | Moderate |
| **High Performance** | CPU-intensive tasks | 100% | 100% | Long/Never |

### Recommended Approach

1. **On battery, light workload** — Use Power Saver or Balanced
2. **On battery, heavy workload** — Use Balanced (not High Performance)
3. **Plugged in** — Use Balanced or High Performance as needed

### Key Settings to Tune

```cmd
# View current plan settings
powercfg /query

# Set minimum processor state to 5% (allows deep idle)
powercfg /setdcvalueindex SCHEME_CURRENT SUB_PROCESSOR PROCTHROTTLEMIN 5

# Set display timeout to 3 minutes on battery
powercfg /setdcvalueindex SCHEME_CURRENT SUB_VIDEO VIDEOIDLE 180
```

---

## 3. Managing Background Processes

Background processes that consume CPU prevent the processor from entering deep C-states.

### Identify Power-Hungry Processes

Use Task Manager's "Power usage" column, or this tool's `optimize` command:

```bash
python -m src.cli optimize
```

### Common High-Impact Background Processes

| Process | Typical Impact | Mitigation |
|---------|---------------|------------|
| Browser (Chrome, Edge) | 5-20% CPU with many tabs | Close unused tabs; use tab suspender extensions |
| Cloud sync (OneDrive, Dropbox) | 2-15% CPU during sync | Pause sync on battery |
| Search indexer (`SearchIndexer.exe`) | 5-10% CPU during indexing | Schedule indexing for plugged-in times |
| Antivirus scans | 10-30% CPU during scan | Configure battery-aware scanning |
| Software updaters | Variable | Disable automatic checks on battery |

### Startup App Management

Reduce the number of apps that launch at startup:

1. **Task Manager** > Startup tab > Disable unnecessary entries
2. **Settings** > Apps > Startup > Toggle off non-essential apps

---

## 4. Display Brightness and Timeout

The display is typically the largest single power consumer on a laptop.

### Brightness

- Every 10% reduction in brightness saves approximately 5-10% of display power draw.
- On modern OLED displays, using dark mode provides additional savings.
- **Recommendation:** Set brightness to 40-50% when on battery.

### Timeout Settings

| Setting | Recommended (Battery) |
|---------|----------------------|
| Turn off display | 2-3 minutes |
| Sleep after | 5-10 minutes |
| Lid close action | Sleep or Hibernate |

### Adaptive Brightness

Enable adaptive brightness to let the ambient light sensor adjust:

```
Settings > System > Display > Brightness > Change brightness automatically when lighting changes
```

---

## 5. Network Adapter Power Management

Network interfaces can consume significant power, especially Wi-Fi.

### Wi-Fi Power Saving

```cmd
# Enable Wi-Fi power saving (via power plan)
powercfg /setdcvalueindex SCHEME_CURRENT 19cbb8fa-5279-450e-9fac-8a3d5fedd0c1 12bbebe6-58d6-4636-95bb-3217ef867c1a 3
```

Values: 1 = Max Performance, 2 = Low Power Saving, 3 = Medium, 4 = Max Power Saving

### Bluetooth

- Disable Bluetooth when not actively using Bluetooth peripherals.
- Bluetooth Low Energy (BLE) devices have minimal impact; classic Bluetooth peripherals have higher power draw.

### Ethernet (Docked)

When docked and using Ethernet:
- Disable Wi-Fi to avoid dual-network power draw.
- Enable Wake-on-LAN only if needed for remote management.

---

## 6. Storage and Disk Power Management

### SSD vs HDD

- **NVMe SSDs** — Lowest power; support aggressive power states (PS3, PS4)
- **SATA SSDs** — Low power; support DevSleep
- **HDDs** — Highest power; spin-down timeout is critical

### Disk Timeout

```cmd
# Set disk timeout to 5 minutes on battery
powercfg /setdcvalueindex SCHEME_CURRENT SUB_DISK DISKIDLE 300
```

### Indexing

Windows Search indexing causes frequent disk I/O. On battery:
- Defer indexing until plugged in
- Exclude large folders (e.g., build artifacts) from indexing

---

## 7. Thermal and Fan Management

Higher temperatures lead to increased leakage current, which increases power consumption.

### Strategies

- Ensure laptop vents are unobstructed.
- Use a cooling pad for sustained heavy workloads.
- In power plan advanced settings, set **System Cooling Policy** to **Passive** on battery (reduces fan speed, allows thermal throttling).

---

## 8. Hibernate vs Sleep

| Feature | Sleep (S3) | Hibernate (S4) | Modern Standby (S0ix) |
|---------|-----------|----------------|----------------------|
| Power consumption | Low (RAM powered) | None (disk only) | Very Low |
| Resume time | 2-5 seconds | 10-30 seconds | <1 second |
| Data loss risk | Power failure = data loss | None | Power failure = data loss |
| Best for | Short breaks | Overnight / travel | Always-on devices |

### Recommendation

- Configure **Hibernate after** to trigger after 60-120 minutes of sleep.
- Use **Fast Startup** (hybrid shutdown) for quick boot times.

```cmd
# Enable hibernate
powercfg /hibernate on

# Set hibernate-after to 120 minutes on battery
powercfg /setdcvalueindex SCHEME_CURRENT SUB_SLEEP HIBERNATEIDLE 7200
```

---

## Summary Checklist

- [ ] Audit and disable unnecessary wake timers
- [ ] Switch to Balanced or Power Saver on battery
- [ ] Close or defer background apps when on battery
- [ ] Reduce display brightness to 40-50%
- [ ] Set short display and sleep timeouts
- [ ] Enable Wi-Fi power saving
- [ ] Disable Bluetooth when not in use
- [ ] Configure passive thermal policy on battery
- [ ] Enable hibernate after extended sleep
- [ ] Review startup applications
