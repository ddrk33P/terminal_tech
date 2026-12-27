#!/usr/bin/python3
import ctypes as C
import os, sys, subprocess, threading, queue
import json, tempfile, shlex, shutil
from pathlib import Path
from urllib.parse import urlparse, unquote
import gi
gi.require_version('Gtk','3.0')
from gi.repository import Gtk, Gdk, GdkPixbuf, GLib
import gi._gi

lib=C.CDLL('libvte-2.91.so.0')
def bind(name, result, args):
    f=getattr(lib,name); f.restype=result; f.argtypes=args; return f
P=C.c_void_p
new=bind('vte_terminal_new',P,[])
class RGBA(C.Structure):
    _fields_=[(n,C.c_double) for n in ('red','green','blue','alpha')]
colorbg=bind('vte_terminal_set_color_background',None,[P,C.POINTER(RGBA)])
clearbg=bind('vte_terminal_set_clear_background',None,[P,C.c_int])
colorfg=bind('vte_terminal_set_color_foreground',None,[P,C.POINTER(RGBA)])
spawn=bind('vte_terminal_spawn_sync',C.c_int,[P,C.c_int,C.c_char_p,C.POINTER(C.c_char_p),C.POINTER(C.c_char_p),C.c_int,P,P,C.POINTER(C.c_int),P,P])
copy=bind('vte_terminal_copy_clipboard_format',None,[P,C.c_int])
has_selection=bind('vte_terminal_get_has_selection',C.c_int,[P])
paste=bind('vte_terminal_paste_clipboard',None,[P])
reset=bind('vte_terminal_reset',None,[P,C.c_int,C.c_int])
current_directory=bind('vte_terminal_get_current_directory_uri',C.c_char_p,[P])

def wallpaper_settings_path():
    return Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config'))) / 'terminal-com-fundo' / 'settings.json'

def read_wallpaper():
    try:
        data = json.loads(wallpaper_settings_path().read_text(encoding='utf-8'))
        path = data.get('wallpaper')
        return path if isinstance(path, str) and os.path.isfile(path) else None
    except (OSError, ValueError, AttributeError):
        return None

def read_preferences():
    try:
        data=json.loads(wallpaper_settings_path().read_text(encoding='utf-8'))
        return data if isinstance(data,dict) else {}
    except (OSError,ValueError):
        return {}

def save_preferences(**changes):
    target=wallpaper_settings_path()
    temporary=None
    try:
        data=read_preferences()
        data.update(changes)
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=target.parent,delete=False) as f:
            temporary=f.name
            json.dump(data,f,ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary,target)
    except OSError as exc:
        print('Não foi possível salvar as opções:',exc,file=sys.stderr)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)

def save_wallpaper(path):
    save_preferences(wallpaper=path)

class App:
    def __init__(self):
        self.dark=bool(read_preferences().get('dark',True))
        Gtk.Settings.get_default().set_property('gtk-application-prefer-dark-theme',self.dark)
        self.win=Gtk.Window(title='terminal_tech')
        self.win.set_default_size(960,620)
        self.win.connect('destroy',self.close)
        box=Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.win.add(box)
        bar=Gtk.Box(spacing=4)
        bar.set_border_width(3); box.pack_start(bar,False,False,0)
        plus=Gtk.Button.new_from_icon_name('list-add-symbolic',Gtk.IconSize.BUTTON)
        plus.set_relief(Gtk.ReliefStyle.NONE); plus.set_tooltip_text('Nova sessão (Ctrl+Shift+T)')
        plus.connect('clicked',self.new_session); bar.pack_start(plus,False,False,0)
        menu=Gtk.MenuButton(label='Opções')
        menu.set_relief(Gtk.ReliefStyle.NONE)
        bar.pack_end(menu,False,False,0)
        pop=Gtk.Popover.new(menu)
        controls=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=8)
        controls.set_border_width(12); pop.add(controls); menu.set_popover(pop)
        for label,fn in [('Escolher foto ou vídeo',self.choose),('Limpar fundo',self.clear)]:
            b=Gtk.Button(label=label); b.connect('clicked',fn); controls.pack_start(b,False,False,0)
        self.dark_toggle=Gtk.CheckButton(label='Modo escuro')
        self.dark_toggle.set_active(self.dark)
        controls.pack_start(self.dark_toggle,False,False,0)
        self.dark_toggle.connect('toggled',self.change_theme)
        self.sound=Gtk.CheckButton(label='Som do vídeo'); controls.pack_start(self.sound,False,False,0)
        self.sound.connect('toggled',self.sound_changed)
        controls.pack_start(Gtk.Label(label='Escurecer fundo'),False,False,0)
        self.dim=Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL,0,0.85,0.05)
        self.dim.set_value(.35); self.dim.set_size_request(140,-1)
        controls.pack_start(self.dim,False,False,0)
        self.dim.connect('value-changed',lambda *_: self.bg.queue_draw())
        controls.show_all()
        self.overlay=Gtk.Overlay(); box.pack_start(self.overlay,True,True,0)
        self.bg=Gtk.DrawingArea(); self.overlay.add(self.bg)
        self.bg.connect('draw',self.draw)
        self.ptr=None; self.term=None; self.term_pointers={}; self.session_count=0
        self.tabs=Gtk.Notebook()
        self.tabs.set_scrollable(True)
        self.tabs.set_show_border(False)
        self.tabs.set_show_tabs(False)
        self.tabs.connect('switch-page',self.switch_session)
        self.overlay.add_overlay(self.tabs)
        css=Gtk.CssProvider()
        css.load_from_data(b'notebook, notebook > stack { background-color: transparent; background-image: none; }')
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.path=None; self.proc=None; self.audio=None; self.stop=None
        self.frame=None; self.frames=queue.Queue(maxsize=1)
        GLib.timeout_add(40,self.tick)
        saved = read_wallpaper()
        if saved:
            self.load(saved)
        self.new_session(initial=True)
        self.win.show_all(); self.term.grab_focus()
    def apply_terminal_color(self,ptr):
        color=RGBA(.9,.94,.91,1) if self.dark or self.path else RGBA(.10,.13,.15,1)
        colorfg(ptr,C.byref(color))

    def refresh_colors(self):
        for ptr in self.term_pointers.values():
            self.apply_terminal_color(ptr)

    def change_theme(self,button):
        self.dark=button.get_active()
        Gtk.Settings.get_default().set_property('gtk-application-prefer-dark-theme',self.dark)
        self.refresh_colors()
        self.bg.queue_draw()
        save_preferences(dark=self.dark)

    def shell(self, args=None, cwd=None):
        args=sys.argv[1:] if args is None else list(args)
        cwd=cwd or os.path.expanduser('~')
        if args and args[0]=='--working-directory' and len(args)>=2:
            cwd=os.path.abspath(args[1]); args=args[2:]
        if args and args[0].startswith('--working-directory='):
            cwd=os.path.abspath(args[0].split('=',1)[1]); args=args[1:]
        if args and args[0] in ('-x','-e','--'):
            mode=args[0]; args=args[1:]
            if mode=='-e' and len(args)==1:
                args=shlex.split(args[0])
        if not args:
            args=[os.environ.get('SHELL','/bin/bash')]
        executable=shutil.which(args[0]) or args[0]
        args[0]=executable
        encoded=[os.fsencode(a) for a in args]
        argv=(C.c_char_p*(len(encoded)+1))(*encoded,None); pid=C.c_int()
        if not spawn(self.ptr,0,os.fsencode(cwd),argv,None,0,None,None,C.byref(pid),None,None):
            self.win.set_title('Falha ao iniciar terminal_tech')
    def new_session(self, *_, initial=False):
        cwd=os.path.expanduser('~')
        if self.ptr:
            uri=current_directory(self.ptr)
            if uri:
                parsed=urlparse(os.fsdecode(uri))
                if parsed.scheme=='file' and parsed.netloc in ('','localhost'):
                    candidate=unquote(parsed.path)
                    if os.path.isdir(candidate): cwd=candidate
        ptr=new()
        term=gi._gi.pygobject_new_full(ptr,False)
        colorbg(ptr,C.byref(RGBA(0,0,0,0)))
        clearbg(ptr,False)
        self.apply_terminal_color(ptr)
        term.set_hexpand(True); term.set_vexpand(True)
        term.connect('key-press-event',self.keys)
        term.connect('child-exited',self.child_exit)
        self.term_pointers[term]=ptr
        self.session_count+=1
        page=self.tabs.append_page(term,Gtk.Label(label='Sessão '+str(self.session_count)))
        self.tabs.set_show_tabs(self.tabs.get_n_pages()>1)
        self.tabs.show_all()
        self.tabs.set_current_page(page)
        self.term=term; self.ptr=ptr
        self.shell(None if initial else [],cwd if not initial else None)
        term.grab_focus()

    def switch_session(self, notebook, page, number):
        if page in self.term_pointers:
            self.term=page
            self.ptr=self.term_pointers[page]
            GLib.idle_add(page.grab_focus)

    def child_exit(self, term, *status):
        page=self.tabs.page_num(term)
        if page<0: return
        if self.tabs.get_n_pages()==1:
            self.win.destroy()
            return
        self.term_pointers.pop(term,None)
        self.tabs.remove_page(page)
        self.tabs.set_show_tabs(self.tabs.get_n_pages()>1)
    def keys(self,widget,event):
        mods=event.state & Gtk.accelerator_get_default_mod_mask()
        key=(Gdk.keyval_name(event.keyval) or '').lower()
        ctrl=Gdk.ModifierType.CONTROL_MASK
        ctrl_shift=ctrl|Gdk.ModifierType.SHIFT_MASK
        if mods == ctrl:
            if key=='c' and has_selection(self.ptr):
                copy(self.ptr,1); return True
            if key=='v':
                paste(self.ptr); return True
        if mods == ctrl_shift:
            if key=='t':
                self.new_session(); return True
            if key=='c':
                copy(self.ptr,1); return True
            if key=='v':
                paste(self.ptr); return True
        return False
    def choose(self,*_):
        d=Gtk.FileChooserDialog(title='Escolha uma foto ou vídeo',parent=self.win,action=Gtk.FileChooserAction.OPEN)
        d.add_buttons('Cancelar',Gtk.ResponseType.CANCEL,'Abrir',Gtk.ResponseType.OK)
        f=Gtk.FileFilter(); f.set_name('Fotos e vídeos'); f.add_pixbuf_formats(); f.add_mime_type('video/*'); d.add_filter(f)
        f=Gtk.FileFilter(); f.set_name('Todos os arquivos'); f.add_pattern('*'); d.add_filter(f)
        path=d.get_filename() if d.run()==Gtk.ResponseType.OK else None
        d.destroy()
        if path: self.load(os.path.abspath(path))
        self.term.grab_focus()
    def halt(self):
        if self.stop: self.stop.set(); self.stop=None
        for p in (self.proc,self.audio):
            if p and p.poll() is None: p.terminate()
        self.proc=None; self.audio=None
        self.frames=queue.Queue(maxsize=1)
    def clear(self,*_):
        self.halt(); self.path=None; self.frame=None; self.bg.queue_draw()
        self.refresh_colors()
        save_wallpaper(None)
    def error(self,msg):
        d=Gtk.MessageDialog(transient_for=self.win,modal=True,message_type=Gtk.MessageType.ERROR,buttons=Gtk.ButtonsType.CLOSE,text=msg)
        d.run(); d.destroy()
    def load(self,path):
        self.halt(); self.frame=None; self.path=path
        self.refresh_colors()
        try:
            self.frame=GdkPixbuf.Pixbuf.new_from_file(path)
            save_wallpaper(path)
            self.bg.queue_draw(); return
        except GLib.Error: pass
        try:
            self.proc=subprocess.Popen(['ffmpeg','-loglevel','error','-re','-stream_loop','-1','-i',path,'-an','-vf','fps=24,scale=960:540:force_original_aspect_ratio=increase,crop=960:540','-pix_fmt','rgb24','-f','rawvideo','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        except OSError:
            self.error('Instale o ffmpeg para reproduzir vídeos.'); return
        stop=threading.Event(); self.stop=stop
        frames=queue.Queue(maxsize=1); self.frames=frames
        p=self.proc
        def read():
            size=960*540*3
            while not stop.is_set():
                data=p.stdout.read(size)
                if len(data)!=size: break
                try: frames.get_nowait()
                except queue.Empty: pass
                try: frames.put_nowait(data)
                except queue.Full: pass
            p.stdout.close()
        threading.Thread(target=read,daemon=True).start()
        save_wallpaper(path)
        self.sound_changed()
    def sound_changed(self,*_):
        if self.audio and self.audio.poll() is None: self.audio.terminate()
        self.audio=None
        if self.sound.get_active() and self.proc and self.path:
            try:
                self.audio=subprocess.Popen(['ffplay','-loglevel','quiet','-nodisp','-vn','-loop','0',self.path],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            except OSError:
                self.error('Instale o ffplay para ouvir o vídeo.')
    def tick(self):
        try:
            data=self.frames.get_nowait()
            self.frame=GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(data),GdkPixbuf.Colorspace.RGB,False,8,960,540,960*3)
            self.bg.queue_draw()
        except queue.Empty: pass
        return True
    def draw(self,w,cr):
        width=w.get_allocated_width(); height=w.get_allocated_height()
        cr.set_source_rgb(*((.04,.05,.05) if self.dark or self.frame else (.96,.97,.98))); cr.paint()
        if self.frame:
            p=self.frame; scale=max(width/p.get_width(),height/p.get_height())
            cr.save(); cr.translate((width-p.get_width()*scale)/2,(height-p.get_height()*scale)/2)
            cr.scale(scale,scale); Gdk.cairo_set_source_pixbuf(cr,p,0,0); cr.paint(); cr.restore()
        if self.frame:
            opacity=max(self.dim.get_value(),.55) if self.dark else self.dim.get_value()
            cr.set_source_rgba(0,0,0,opacity); cr.paint()
    def close(self,*_):
        self.halt(); Gtk.main_quit()

if __name__=='__main__':
    app=App()
    Gtk.main()
