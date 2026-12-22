# Power States Guide

A reference on CPU and system power states relevant to Windows power management and battery optimisation.

---

## CPU C-States (Idle States)

C-states control how much of the CPU is powered down when idle. Deeper C-states save more power but take longer to resume.

| State | Name | Description | Wake Latency | Power Savings |
|-------|------|-------------|-------------|---------------|
| **C0** | Active | CPU is executing instructions | — | None (full power) |
| **C1** | Halt | Clock signal to the core is stopped; can resume almost instantly | ~1 us | Low |
| **C1E** | Enhanced Halt | C1 + voltage reduction | ~2 us | Low-Medium |
| **C2** | Stop-Clock | Core clock is stopped; external bus snooping still active | ~10 us | Medium |
| **C3** | Sleep | Core clock stopped; cache maintained but no snooping | ~50 us | Medium-High |
| **C6** | Power Gating | Core voltage reduced to near zero; cache flushed to last-level cache | ~100 us | High |
| **C7+** | Deep Power Down | Entire core can be power-gated; L1/L2 caches flushed | ~200 us | Very High |

### How Windows Uses C-States

The Windows kernel power manager works with the CPU's firmware (via ACPI) to transition idle cores into deeper C-states. When a core has no runnable threads, the OS issues a `HLT` instruction (C1) or uses `MWAIT` with a target C-state hint. The CPU's power management unit then transitions the core.

**Key insight for battery life:** Keeping cores in deep C-states (C6+) for longer periods is one of the most effective ways to reduce power consumption. Unnecessary background activity that wakes cores frequently prevents this.

---

## CPU P-States (Performance States)

P-states control the **frequency and voltage** of active CPU cores. Lower P-states reduce power at the cost of performance.

| State | Description |
|-------|-------------|
| **P0** | Maximum frequency, maximum voltage |
| **P1** | Slightly reduced frequency/voltage |
| **P2–Pn** | Progressively lower frequency/voltage |

### Frequency Scaling on Windows

Windows uses the **Collaborative Processor Performance Control (CPPC)** or **legacy SpeedStep/Cool'n'Quiet** mechanisms:

1. The OS power policy (power plan) sets minimum and maximum processor states.
2. The CPU's internal power management can further adjust within those bounds.
3. `powercfg /query` reveals the configured min/max processor percentages.

**Example:** A "Balanced" plan might set:
- Minimum processor state: 5% (allows very low frequency when idle)
- Maximum processor state: 100% (full turbo when needed)

A "High Performance" plan often sets minimum to 100%, preventing any frequency reduction — wasteful on battery.

---

## System S-States (Sleep States)

S-states define the entire system's power level, from fully on to fully off.

| State | Name | Description | Power Draw | Resume Time |
|-------|------|-------------|-----------|-------------|
| **S0** | Working | System is fully on and running | Full | — |
| **S0ix** | Modern Standby | System appears off but can wake instantly for network activity; similar to smartphone sleep | Very Low | <1 s |
| **S1** | Power On Suspend | CPU stops executing; CPU and RAM remain powered | Medium | Fast |
| **S2** | (Rarely used) | CPU powered off; RAM powered | Low-Medium | Medium |
| **S3** | Suspend to RAM (Sleep) | RAM remains powered; everything else off | Low | 2-5 s |
| **S4** | Hibernate | RAM contents saved to disk; system fully powered off | None (off) | 10-30 s |
| **S5** | Soft Off | System is off but PSU maintains standby power for wake | Minimal | Full boot |

### Modern Standby (S0ix / Connected Standby)

Modern Standby is the dominant sleep model on current Windows devices. Instead of the classic S3 sleep:

- The system enters a **low-power idle** state while maintaining network connectivity.
- Apps registered as "background tasks" can run briefly during standby.
- The display is off, but the CPU periodically wakes to check for updates, emails, etc.

**Battery impact:** A poorly configured Modern Standby device can drain significantly in "sleep" because background tasks or network activity keep waking the CPU. This is a common source of unexpected battery drain.

### How to Check Your System's Sleep Support

```cmd
powercfg /a
```

This command lists all supported sleep states. Modern devices typically show:

```
Standby (S0 Low Power Idle) Network Connected
Hibernate
Fast Startup
```

---

## Power State Transitions and Battery Life

### The Idle Residency Principle

Battery life is dominated by **how long the system stays in its deepest idle state**. A device that spends 95% of its time in deep C-states (C6/C7) with the system in S0ix will have excellent battery life — even if the remaining 5% is at full turbo.

### Common Causes of Poor Idle Residency

| Cause | Effect | Mitigation |
|-------|--------|------------|
| Background app polling | Frequent CPU wakes from C6 to C0 | Reduce polling intervals; use event-driven architectures |
| Wake timers | Force system out of sleep | Audit with `powercfg /waketimers` |
| Network activity | Prevents deep sleep in Modern Standby | Disable "wake on LAN" for non-essential adapters |
| USB devices | May prevent certain C-states | Use USB selective suspend |
| High min processor state | CPU never reduces frequency | Set min processor state to 5% in power plan |

### Windows Tools for Power Analysis

| Tool | Purpose |
|------|---------|
| `powercfg /batteryreport` | Detailed battery usage history |
| `powercfg /sleepstudy` | Modern Standby drain analysis |
| `powercfg /energy` | 60-second energy audit |
| `powercfg /srumutil` | System Resource Usage Monitor data |
| Windows Performance Recorder (WPR) | Detailed CPU/disk/network tracing |
| Windows Performance Analyzer (WPA) | Visualise WPR traces |

---

## Further Reading

- [Microsoft Docs: System Power States](https://learn.microsoft.com/en-us/windows/win32/power/system-power-states)
- [Microsoft Docs: Processor Power Management](https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/powercfg-command-line-options)
- [Intel: CPU C-States and P-States](https://www.intel.com/content/www/us/en/developer/articles/technical/software-security-guidance/best-practices/power-management-states.html)
- [Microsoft Docs: Modern Standby](https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/modern-standby)
