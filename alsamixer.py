#!/usr/bin/env python3

# File: alsamixer.py
# Author: Hadi Cahyadi <cumulus13@gmail.com>
# Date: 2026-01-05
# Description: Audio Mixer CLI - Multiplatform (Linux/Windows/macOS)
# License: MIT

"""
Audio Mixer CLI - Multiplatform (Linux/Windows/macOS)
Vertical bars like alsamixer
Dependencies: 
  - Linux: pip install pyalsaaudio pulsectl
  - Windows: pip install pycaw
  - macOS: (uses osascript, no deps needed)
"""

import sys
import platform
import subprocess
from rich.console import Console
from rich.layout import Layout
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.live import Live
from rich.columns import Columns
from rich.align import Align
from rich import box
import time

SYSTEM = platform.system()
BACKEND = None

# Import platform-specific keyboard input
if SYSTEM == "Windows":
    import msvcrt
else:
    import tty
    import termios

# Try to import audio libraries based on OS
if SYSTEM == "Linux":
    try:
        import alsaaudio
        BACKEND = "alsa"
    except ImportError:
        try:
            import pulsectl
            BACKEND = "pulse"
        except ImportError:
            try:
                subprocess.run(["amixer"], capture_output=True, check=True)
                BACKEND = "amixer"
            except (subprocess.CalledProcessError, FileNotFoundError):
                BACKEND = "dummy"
                
elif SYSTEM == "Windows":
    try:
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        from comtypes import CLSCTX_ALL
        from ctypes import cast, POINTER
        BACKEND = "pycaw"
    except ImportError:
        BACKEND = "dummy"
        
elif SYSTEM == "Darwin":
    try:
        subprocess.run(["osascript", "-e", "output volume of (get volume settings)"], 
                      capture_output=True, check=True)
        BACKEND = "osascript"
    except (subprocess.CalledProcessError, FileNotFoundError):
        BACKEND = "dummy"
else:
    BACKEND = "dummy"


class AudioMixer:
    def __init__(self):
        self.console = Console()
        self.running = True
        self.selected_index = 0
        self.channels = []
        self.bar_height = 20
        
        if BACKEND == "alsa":
            self.init_alsa()
        elif BACKEND == "pulse":
            self.pulse = pulsectl.Pulse('audio-mixer-cli')
        elif BACKEND == "pycaw":
            self.init_pycaw()
        elif BACKEND == "osascript":
            pass
        else:
            self.console.print("[yellow]⚠ Warning: Using dummy mode[/yellow]")
            
    def init_alsa(self):
        """Initialize ALSA mixers"""
        self.alsa_mixers = []
        try:
            cards = alsaaudio.cards()
            for card in cards[:1]:
                mixers = alsaaudio.mixers(cardindex=alsaaudio.card_indexes()[0])
                for mixer_name in mixers:
                    try:
                        m = alsaaudio.Mixer(mixer_name)
                        self.alsa_mixers.append({'name': mixer_name, 'mixer': m})
                    except alsaaudio.ALSAAudioError:
                        pass
        except Exception as e:
            self.console.print(f"[red]ALSA Error: {e}[/red]")
    
    def init_pycaw(self):
        """Initialize Windows PYCAW"""
        try:
            from pycaw.pycaw import ISimpleAudioVolume
            
            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            self.pycaw_volume = cast(interface, POINTER(IAudioEndpointVolume))
            
            self.pycaw_sessions = []
            sessions = AudioUtilities.GetAllSessions()
            for session in sessions:
                if session.Process and session.Process.name():
                    volume = session._ctl.QueryInterface(ISimpleAudioVolume)
                    self.pycaw_sessions.append({
                        'name': session.Process.name(),
                        'session': session,
                        'volume_interface': volume
                    })
        except Exception as e:
            self.console.print(f"[red]Windows Audio Error: {e}[/red]")
            self.pycaw_sessions = []
    
    def get_color_for_level(self, level):
        """Return gradient color based on volume level"""
        if level >= 90:
            return "bright_red"
        elif level >= 75:
            return "red"
        elif level >= 60:
            return "yellow"
        elif level >= 45:
            return "bright_green"
        elif level >= 30:
            return "green"
        elif level >= 15:
            return "cyan"
        else:
            return "blue"
    
    def get_channels(self):
        """Get audio channels based on backend"""
        self.channels = []
        
        if BACKEND == "alsa":
            for item in self.alsa_mixers:
                try:
                    vol = item['mixer'].getvolume()[0]
                    mute = item['mixer'].getmute()[0] if hasattr(item['mixer'], 'getmute') else 0
                    self.channels.append({
                        'name': item['name'],
                        'volume': vol,
                        'mute': bool(mute),
                        'mixer': item['mixer']
                    })
                except:
                    pass
                    
        elif BACKEND == "pulse":
            sinks = self.pulse.sink_list()
            for sink in sinks:
                vol = int(sink.volume.values[0] * 100)
                self.channels.append({
                    'name': sink.description or sink.name,
                    'volume': vol,
                    'mute': bool(sink.mute),
                    'sink': sink
                })
                
        elif BACKEND == "amixer":
            try:
                result = subprocess.run(
                    ["amixer", "sget", "Master"],
                    capture_output=True, text=True, check=True
                )
                for line in result.stdout.split('\n'):
                    if '[' in line and '%' in line:
                        vol_str = line.split('[')[1].split('%')[0]
                        mute = '[off]' in line
                        self.channels.append({
                            'name': 'Master',
                            'volume': int(vol_str),
                            'mute': mute
                        })
                        break
            except:
                pass
                
        elif BACKEND == "pycaw":
            try:
                vol = self.pycaw_volume.GetMasterVolumeLevelScalar() * 100
                mute = self.pycaw_volume.GetMute()
                self.channels.append({
                    'name': 'Master',
                    'volume': int(vol),
                    'mute': bool(mute),
                    'type': 'master'
                })
                
                for sess_info in self.pycaw_sessions:
                    try:
                        vol_interface = sess_info['volume_interface']
                        vol = vol_interface.GetMasterVolume() * 100
                        mute = vol_interface.GetMute()
                        app_name = sess_info['name'].replace('.exe', '')
                        self.channels.append({
                            'name': app_name,
                            'volume': int(vol),
                            'mute': bool(mute),
                            'type': 'app',
                            'session': sess_info
                        })
                    except:
                        pass
            except Exception as e:
                pass
                
        elif BACKEND == "osascript":
            try:
                result = subprocess.run(
                    ["osascript", "-e", "output volume of (get volume settings)"],
                    capture_output=True, text=True, check=True
                )
                vol = int(result.stdout.strip())
                mute_result = subprocess.run(
                    ["osascript", "-e", "output muted of (get volume settings)"],
                    capture_output=True, text=True
                )
                mute = mute_result.stdout.strip() == "true"
                self.channels.append({
                    'name': 'System',
                    'volume': vol,
                    'mute': mute
                })
            except:
                pass
        else:
            self.channels = [
                {'name': 'Master', 'volume': 75, 'mute': False},
                {'name': 'PCM', 'volume': 60, 'mute': False},
                {'name': 'Headphone', 'volume': 85, 'mute': False},
                {'name': 'Speaker', 'volume': 45, 'mute': True},
            ]
    
    def set_volume(self, index, delta):
        """Change volume by delta"""
        if not (0 <= index < len(self.channels)):
            return
            
        channel = self.channels[index]
        new_vol = max(0, min(100, channel['volume'] + delta))
        
        if BACKEND == "alsa":
            channel['mixer'].setvolume(int(new_vol))
        elif BACKEND == "pulse":
            new_vol_pulse = new_vol / 100.0
            self.pulse.volume_set_all_chans(channel['sink'], new_vol_pulse)
        elif BACKEND == "amixer":
            subprocess.run(["amixer", "sset", "Master", f"{int(new_vol)}%"], 
                          capture_output=True)
        elif BACKEND == "pycaw":
            try:
                if channel.get('type') == 'master':
                    self.pycaw_volume.SetMasterVolumeLevelScalar(new_vol / 100.0, None)
                elif channel.get('type') == 'app':
                    vol_interface = channel['session']['volume_interface']
                    vol_interface.SetMasterVolume(new_vol / 100.0, None)
            except Exception as e:
                pass
        elif BACKEND == "osascript":
            subprocess.run(["osascript", "-e", f"set volume output volume {int(new_vol)}"],
                          capture_output=True)
        else:
            channel['volume'] = int(new_vol)
    
    def toggle_mute(self, index):
        """Toggle mute status"""
        if not (0 <= index < len(self.channels)):
            return
            
        channel = self.channels[index]
        new_mute = not channel['mute']
        
        if BACKEND == "alsa":
            try:
                channel['mixer'].setmute(1 if new_mute else 0)
            except:
                pass
        elif BACKEND == "pulse":
            self.pulse.mute(channel['sink'], mute=int(new_mute))
        elif BACKEND == "amixer":
            subprocess.run(["amixer", "sset", "Master", "toggle"], 
                          capture_output=True)
        elif BACKEND == "pycaw":
            try:
                if channel.get('type') == 'master':
                    self.pycaw_volume.SetMute(int(new_mute), None)
                elif channel.get('type') == 'app':
                    vol_interface = channel['session']['volume_interface']
                    vol_interface.SetMute(int(new_mute), None)
            except Exception as e:
                pass
        elif BACKEND == "osascript":
            mute_val = "true" if new_mute else "false"
            subprocess.run(["osascript", "-e", f"set volume output muted {mute_val}"],
                          capture_output=True)
        else:
            channel['mute'] = new_mute
    
    def create_vertical_bar(self, volume, mute, is_selected):
        """Create vertical volume bar like alsamixer"""
        color = self.get_color_for_level(volume)
        filled_blocks = int((volume / 100) * self.bar_height)
        
        bar = Text()
        
        # Volume percentage at top
        vol_text = f"{volume:3d}" if not mute else " MM"
        bar.append(f"{vol_text}\n", style="bold yellow" if is_selected else "white")
        
        # Top of bar
        bar.append("┌───┐\n", style="white")
        
        # Bar body (from top to bottom)
        for i in range(self.bar_height):
            row_index = self.bar_height - 1 - i
            
            if row_index < filled_blocks and not mute:
                # Filled part with gradient color
                bar.append("│", style="white")
                bar.append("███", style=f"bold {color}")
                bar.append("│\n", style="white")
            elif mute:
                # Muted - show pattern
                if i % 2 == 0:
                    bar.append("│", style="white")
                    bar.append("M M", style="dim white")
                    bar.append("│\n", style="white")
                else:
                    bar.append("│   │\n", style="dim white")
            else:
                # Empty part
                bar.append("│   │\n", style="dim white")
        
        # Bottom of bar
        bar.append("└───┘\n", style="white")
        
        # Status indicator
        if mute:
            bar.append(" MUTE", style="bold red")
        else:
            bar.append("  🔊 ", style="green")
        
        return bar
    
    def create_channel_display(self, index, channel, is_selected):
        """Create a single channel display"""
        bar = self.create_vertical_bar(channel['volume'], channel['mute'], is_selected)
        
        # Channel name at bottom
        name = channel['name'][:8].center(8)
        
        name_style = "bold black on yellow" if is_selected else "cyan"
        
        result = Text()
        result.append(bar)
        result.append("\n")
        result.append(f"{name}", style=name_style)
        
        return Panel(
            Align.center(result),
            box=box.HEAVY if is_selected else box.SQUARE,
            border_style="yellow" if is_selected else "dim white",
            padding=(0, 0)
        )
    
    def generate_display(self):
        """Generate the mixer display"""
        self.get_channels()
        
        if not self.channels:
            return Panel("No audio channels found", style="red")
        
        # Create columns for each channel
        channel_panels = []
        for i, channel in enumerate(self.channels):
            is_selected = (i == self.selected_index)
            panel = self.create_channel_display(i, channel, is_selected)
            channel_panels.append(panel)
        
        # Controls info
        controls = Text()
        controls.append("F6", style="bold cyan")
        controls.append("/", style="white")
        controls.append("Tab", style="bold cyan")
        controls.append(" Select   ", style="white")
        
        controls.append("←/→", style="bold cyan")
        controls.append(" Volume   ", style="white")
        
        controls.append("M", style="bold cyan")
        controls.append(" Mute   ", style="white")
        
        controls.append("Q", style="bold cyan")
        controls.append("/", style="white")
        controls.append("Esc", style="bold cyan")
        controls.append(" Quit", style="white")
        
        # Backend info
        backend_info = Text()
        backend_info.append(f"Backend: {BACKEND.upper()}", style="dim green")
        backend_info.append(f"  │  ", style="dim white")
        backend_info.append(f"OS: {SYSTEM}", style="dim green")
        
        # Main layout
        layout = Layout()
        layout.split_column(
            Layout(name="title", size=3),
            Layout(name="channels", ratio=1),
            Layout(name="controls", size=3),
            Layout(name="info", size=3)
        )
        
        layout["title"].update(Panel(
            Align.center(Text("Audio Mixer", style="bold cyan")),
            style="cyan"
        ))
        
        layout["channels"].update(Columns(channel_panels, expand=True, equal=True))
        layout["controls"].update(Panel(controls, style="white"))
        layout["info"].update(Panel(backend_info, style="dim"))
        
        return layout
    
    def get_key_windows(self):
        """Get keyboard input on Windows"""
        if msvcrt.kbhit():
            ch = msvcrt.getch()
            
            if ch in (b'q', b'Q', b'\x1b'):  # Q or Escape
                return 'q'
            elif ch in (b'm', b'M'):
                return 'm'
            elif ch in (b'\t', b'\x06'):  # Tab or F6
                return 'right'
            elif ch == b'\xe0':
                ch2 = msvcrt.getch()
                if ch2 == b'H':
                    return 'up'
                elif ch2 == b'P':
                    return 'down'
                elif ch2 == b'M':
                    return 'right'
                elif ch2 == b'K':
                    return 'left'
        return None
    
    def get_key_unix(self):
        """Get keyboard input on Unix/Linux/macOS"""
        fd = sys.stdin.fileno()
        old_settings = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            ch = sys.stdin.read(1)
            
            if ch in ('q', 'Q', '\x1b'):
                return 'q'
            elif ch in ('m', 'M'):
                return 'm'
            elif ch == '\t':
                return 'tab'
            elif ch == '\x1b':
                ch = sys.stdin.read(2)
                if ch == '[A':
                    return 'up'
                elif ch == '[B':
                    return 'down'
                elif ch == '[C':
                    return 'right'
                elif ch == '[D':
                    return 'left'
                elif ch == '[17~':  # F6
                    return 'tab'
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
        return None
    
    def handle_input(self):
        """Handle keyboard input"""
        if SYSTEM == "Windows":
            key = self.get_key_windows()
        else:
            key = self.get_key_unix()
        
        if key == 'q':
            self.running = False
        elif key in ('right', 'tab'):
            self.selected_index = (self.selected_index + 1) % len(self.channels)
        elif key == 'left':
            if self.selected_index > 0:
                self.selected_index -= 1
        elif key == 'up':
            self.set_volume(self.selected_index, 5)
        elif key == 'down':
            self.set_volume(self.selected_index, -5)
        elif key == 'm':
            self.toggle_mute(self.selected_index)
    
    def run(self):
        """Main loop"""
        try:
            with Live(self.generate_display(), refresh_per_second=10, screen=True) as live:
                while self.running:
                    self.handle_input()
                    live.update(self.generate_display())
                    time.sleep(0.05)
        except KeyboardInterrupt:
            pass
        finally:
            if BACKEND == "pulse":
                self.pulse.close()


if __name__ == "__main__":
    mixer = AudioMixer()
    mixer.run()