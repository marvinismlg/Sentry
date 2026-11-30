"""Standalone SENTRY profile manager. Stop SENTRY before running."""
from pathlib import Path
import shutil
import customtkinter as ctk
from tkinter import messagebox, simpledialog
import json
from PIL import Image

MUTED = "#9ca3af"
HISTORY_FILE = Path(__file__).resolve().parent / "authentication_history.json"

FACES_DIR = Path(__file__).resolve().parent / 'faces'
VOICE_DIR = Path.home() / 'voice_profiles'
ctk.set_appearance_mode('dark')
ctk.set_default_color_theme('blue')


def scan_profiles():
    profiles = {}
    def profile(name):
        return profiles.setdefault(name, {'faces': [], 'voice': None, 'samples': 0, 'cache': False})
    if FACES_DIR.exists():
        for p in sorted(FACES_DIR.iterdir()):
            if not p.is_symlink() and p.is_file() and p.suffix.lower() in ('.jpg', '.jpeg', '.png'):
                profile(p.stem)['faces'].append(p)
    if VOICE_DIR.exists():
        for p in sorted(VOICE_DIR.iterdir()):
            if p.is_symlink() or not p.is_dir():
                continue
            entry = profile(p.name)
            entry['voice'] = p
            entry['samples'] = sum(s.is_file() for s in p.glob('sample_*.wav'))
            entry['cache'] = (p / 'embeddings.pt').is_file()
    return dict(sorted(profiles.items()))


class ProfileManager(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title('SENTRY | Profile Administration')
        self.geometry('780x680')
        self.minsize(570, 420)
        self.configure(fg_color='#0b1220')
        ctk.CTkLabel(self, text='PROFILE ADMINISTRATION', font=ctk.CTkFont(size=26, weight='bold')).pack(pady=(20, 5))
        ctk.CTkLabel(self, text='Stop SENTRY before modifying profiles. Restart it afterward.', text_color='#fbbf24', wraplength=500).pack(padx=15, pady=5)
        self.summary = ctk.CTkLabel(self, text='')
        self.summary.pack(pady=5)
        self.scroll = ctk.CTkScrollableFrame(self)
        self.scroll.pack(fill='both', expand=True, padx=20, pady=10)
        ctk.CTkButton(self, text='REFRESH PROFILES', command=self.refresh).pack(pady=(5, 20))
        self.enrollment = None
        self.history_window = None
        self.camera_window = None
        self.protocol('WM_DELETE_WINDOW', self.close_admin)
        controls = ctk.CTkFrame(self)
        controls.pack(pady=(0, 10))
        for label, command in [('ENROLL FACE', self.enroll_face), ('ENROLL VOICE', self.enroll_voice), ('VIEW HISTORY', self.show_history)]:
            ctk.CTkButton(controls, text=label, command=command).pack(side='left', padx=5)
        self.refresh()

    def refresh(self):
        for widget in self.scroll.winfo_children():
            widget.destroy()
        try:
            profiles = scan_profiles()
        except OSError as exc:
            self.summary.configure(text='Unable to read profiles')
            messagebox.showerror('Profile scan failed', str(exc), parent=self)
            return
        complete = sum(bool(p['faces']) and p['samples'] >= 3 for p in profiles.values())
        self.summary.configure(text=f'{len(profiles)} users | {complete} complete by file count')
        if not profiles:
            ctk.CTkLabel(self.scroll, text='No enrolled profiles found.').pack(pady=30)
        for name, p in profiles.items():
            card = ctk.CTkFrame(self.scroll, fg_color='#172337')
            card.pack(fill='x', padx=5, pady=6)
            ctk.CTkLabel(card, text=name, font=ctk.CTkFont(size=22, weight='bold')).pack(anchor='w', padx=15, pady=(12, 4))
            for label, ok in [(f"Face images: {len(p['faces'])}", bool(p['faces'])), (f"Voice samples: {p['samples']} (minimum 3)", p['samples'] >= 3), ('Embedding cache: ' + ('Present' if p['cache'] else 'Missing'), p['cache'])]:
                ctk.CTkLabel(card, text=label, text_color='#2ecc71' if ok else '#f87171').pack(anchor='w', padx=15)
            actions = ctk.CTkFrame(card, fg_color='transparent')
            actions.pack(fill='x', padx=12, pady=12)
            for mode, enabled in [('face', bool(p['faces'])), ('voice', p['voice'] is not None), ('both', True)]:
                ctk.CTkButton(actions, text='Delete ' + mode.title(), width=110, fg_color='#b91c1c', hover_color='#991b1b', state='normal' if enabled else 'disabled', command=lambda n=name, m=mode: self.delete(n, m)).pack(side='left', padx=3)

    def delete(self, name, mode):
        if self.enrollment is not None or self.camera_window is not None:
            return
        if mode not in ('face', 'voice', 'both'):
            return
        if not messagebox.askyesno('Permanent deletion', f'Delete {mode} profile data for {name}?\nVoice deletion includes all files in that user folder.\n\nConfirm SENTRY is closed before continuing. This cannot be undone.', parent=self):
            return
        errors = []
        try:
            p = scan_profiles().get(name)
            if p is None:
                self.refresh()
                return
            if mode in ('face', 'both'):
                for path in p['faces']:
                    try:
                        if path.is_symlink() or path.parent.resolve() != FACES_DIR.resolve():
                            raise ValueError('Unsafe face path')
                        path.unlink()
                    except (OSError, ValueError) as exc:
                        errors.append(str(exc))
            if mode in ('voice', 'both') and p['voice'] is not None:
                path = p['voice']
                try:
                    if path.is_symlink() or path.parent.resolve() != VOICE_DIR.resolve():
                        raise ValueError('Unsafe voice path')
                    shutil.rmtree(path)
                except (OSError, ValueError) as exc:
                    errors.append(str(exc))
        except OSError as exc:
            errors.append(str(exc))
        self.refresh()
        if errors:
            messagebox.showerror('Deletion incomplete', '\n'.join(errors), parent=self)
        else:
            messagebox.showinfo('Profile updated', 'Selected data deleted. Restart SENTRY before authentication.', parent=self)


    def close_admin(self):
        if self.enrollment is not None or self.camera_window is not None:
            messagebox.showinfo('Administration', 'Close enrollment first.', parent=self)
            return
        self.destroy()

    def enroll_voice(self):
        if self.enrollment is not None or self.camera_window is not None:
            return
        try:
            from voice_enrollment import VoiceEnrollmentWindow
            self.enrollment = VoiceEnrollmentWindow(self, on_close=self.enrollment_closed)
            self.enrollment.grab_set()
        except Exception as exc:
            if self.enrollment is not None:
                self.enrollment.destroy()
            self.enrollment = None
            messagebox.showerror('Voice enrollment', str(exc), parent=self)

    def enrollment_closed(self):
        self.enrollment = None
        self.refresh()

    def enroll_face(self):
        if self.enrollment is not None or self.camera_window is not None:
            return
        import cv2
        camera = cv2.VideoCapture(0, cv2.CAP_V4L2)
        if not camera.isOpened():
            camera.release()
            camera = cv2.VideoCapture(0)
        if not camera.isOpened():
            camera.release()
            messagebox.showerror('Camera', 'Camera unavailable. Close SENTRY first.', parent=self)
            return
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        window = ctk.CTkToplevel(self)
        self.camera_window = window
        window.title('Enroll Face')
        window.transient(self)
        window.grab_set()
        preview = ctk.CTkLabel(window, text='Starting camera...')
        preview.pack(padx=15, pady=15)
        frame = None
        job = None
        def close():
            if job is not None:
                window.after_cancel(job)
            camera.release()
            self.camera_window = None
            window.destroy()
            self.refresh()
        def update():
            nonlocal frame, job
            ok, current = camera.read()
            if ok:
                frame = current
                img = Image.fromarray(cv2.cvtColor(current, cv2.COLOR_BGR2RGB))
                preview.image = ctk.CTkImage(img, size=(480, 360))
                preview.configure(image=preview.image, text='')
            else:
                frame = None
                preview.configure(image=None, text='Camera frame unavailable')
            job = window.after(50, update)
        def capture():
            if frame is None:
                return
            snapshot = frame.copy()
            name = simpledialog.askstring('Enroll Face', 'Enter name exactly matching voice profile:', parent=window)
            if name is None:
                return
            name = name.strip()
            if not name or name in ('.', '..') or '/' in name or chr(92) in name:
                messagebox.showerror('Invalid name', 'Enter a name without slashes.', parent=window)
                return
            try:
                import face_recognition as face_lib
                rgb = cv2.cvtColor(snapshot, cv2.COLOR_BGR2RGB)
                locations = face_lib.face_locations(rgb)
                if len(locations) != 1 or len(face_lib.face_encodings(rgb, locations)) != 1:
                    raise ValueError('Expected exactly one encodable face.')
                FACES_DIR.mkdir(parents=True, exist_ok=True)
                path = FACES_DIR / (name + '.jpg')
                if path.is_symlink():
                    raise ValueError('Unsafe face path')
                if path.exists() and not messagebox.askyesno('Replace face', f'Replace {name}?', parent=window):
                    return
                if not cv2.imwrite(str(path), snapshot):
                    raise OSError('Could not save image')
                messagebox.showinfo('Face enrolled', f'Saved {path.name}', parent=window)
                close()
            except Exception as exc:
                messagebox.showerror('Enroll face', str(exc), parent=window)
        ctk.CTkButton(window, text='CAPTURE FACE', command=capture).pack(pady=10)
        window.protocol('WM_DELETE_WINDOW', close)
        update()

    def read_history(self):
        if not HISTORY_FILE.exists():
            return []
        with HISTORY_FILE.open(encoding='utf-8') as f:
            data = json.load(f)
        if not isinstance(data, list) or not all(isinstance(e, dict) for e in data):
            raise ValueError('Invalid history format')
        return data

    def clear_history(self):
        if not messagebox.askyesno('Clear history', 'Permanently clear history? Confirm SENTRY is stopped.', parent=self.history_window):
            return
        try:
            temp = HISTORY_FILE.with_suffix('.tmp')
            temp.write_text('[]', encoding='utf-8')
            temp.replace(HISTORY_FILE)
            self.refresh_history()
        except OSError as exc:
            messagebox.showerror('History', str(exc), parent=self.history_window)

    def show_history(self):
        if (
            self.history_window is not None
            and self.history_window.winfo_exists()
        ):
            self.history_window.lift()
            self.history_window.focus()
            return

        self.history_window = ctk.CTkToplevel(self)
        self.history_window.title("SENTINEL | Authentication History")
        self.history_window.geometry("650x600")
        self.history_window.minsize(450, 350)

        self.history_window.transient(self)

        header = ctk.CTkFrame(
            self.history_window,
            fg_color="transparent"
        )
        header.pack(fill="x", padx=20, pady=(20, 10))

        ctk.CTkLabel(
            header,
            text="AUTHENTICATION HISTORY",
            font=ctk.CTkFont(size=24, weight="bold")
        ).pack(anchor="w")

        ctk.CTkLabel(
            header,
            text="Recorded security verification attempts",
            text_color="gray"
        ).pack(anchor="w")

        self.history_scroll = ctk.CTkScrollableFrame(
            self.history_window
        )
        self.history_scroll.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=10
        )

        buttons = ctk.CTkFrame(
            self.history_window,
            fg_color="transparent"
        )
        buttons.pack(fill="x", padx=20, pady=(5, 20))

        ctk.CTkButton(
            buttons,
            text="REFRESH",
            command=self.refresh_history
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            buttons,
            text="CLEAR HISTORY",
            fg_color="#9B2226",
            hover_color="#6E171B",
            command=self.clear_history
        ).pack(side="right")

        self.refresh_history()


    def refresh_history(self):
        if (
            self.history_window is None
            or not self.history_window.winfo_exists()
        ):
            return

        try:
            self.authentication_history = self.read_history()
        except (OSError, ValueError) as exc:
            messagebox.showerror("History", str(exc), parent=self.history_window)
            return

        for widget in self.history_scroll.winfo_children():
            widget.destroy()

        if not self.authentication_history:
            ctk.CTkLabel(
                self.history_scroll,
                text="No authentication attempts recorded yet.",
                text_color="gray"
            ).pack(pady=30)
            return

        for entry in self.authentication_history:
            card = ctk.CTkFrame(
                self.history_scroll,
                corner_radius=10
            )
            card.pack(fill="x", padx=5, pady=6)

            success = entry.get("result") == "ACCESS GRANTED"
            color = "#2ECC71" if success else "#E74C3C"

            ctk.CTkLabel(
                card,
                text=entry.get("result", "UNKNOWN"),
                text_color=color,
                font=ctk.CTkFont(size=16, weight="bold")
            ).pack(anchor="w", padx=15, pady=(12, 3))

            ctk.CTkLabel(
                card,
                text=entry.get("timestamp", "Unknown time"),
                text_color="gray"
            ).pack(anchor="w", padx=15)

            ctk.CTkLabel(
                card,
                text=f"Face: {entry.get('face', 'Unknown')}",
            ).pack(anchor="w", padx=15, pady=(8, 0))

            ctk.CTkLabel(
                card,
                text=f"Voice: {entry.get('voice', 'Not verified')}",
            ).pack(anchor="w", padx=15)

            ctk.CTkLabel(
                card,
                text=f"Reason: {entry.get('reason', 'No details')}",
                wraplength=500,
                justify="left"
            ).pack(anchor="w", padx=15, pady=(5, 12))


if __name__ == '__main__':
    ProfileManager().mainloop()
