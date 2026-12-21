"""Bounded source-file operations using directory descriptors and no symlink traversal."""
import base64
import contextlib
import hashlib
import os
import re
import stat
import uuid

MAX_FILE_BYTES = 512 * 1024
MAX_REQUEST_BYTES = 768 * 1024
PROTECTED = {'.git', 'var', 'secrets', '.ssh'}

def parts(path, root_ok=False):
    if root_ok and path in ('', '.'):
        return []
    if not isinstance(path, str) or not path or path.startswith('/') or '\\' in path or len(path) > 2048:
        raise ValueError('Use a relative source path')
    result = path.split('/')
    for value in result:
        if value in ('', '.', '..') or value in PROTECTED or value.startswith('.env') or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError('Protected or invalid source path')
    return result

class Files:
    def __init__(self, root):
        self.root = os.fspath(root)

    @contextlib.contextmanager
    def directory(self, path=''):
        chain = parts(path, root_ok=True)
        fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for name in chain:
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd); fd = child
            yield fd
        finally:
            os.close(fd)

    @contextlib.contextmanager
    def parent(self, path):
        chain = parts(path)
        with self.directory('/'.join(chain[:-1])) as fd:
            yield fd, chain[-1]

    def raw(self, path):
        with self.parent(path) as (parent, name):
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError('Only regular, non-hardlinked source files can be read')
                if info.st_size > MAX_FILE_BYTES:
                    raise ValueError('File exceeds 512 KiB limit')
                with os.fdopen(os.dup(fd), 'rb') as stream:
                    data = stream.read(MAX_FILE_BYTES + 1)
                if len(data) > MAX_FILE_BYTES:
                    raise ValueError('File exceeds 512 KiB limit')
                return data
            finally:
                os.close(fd)

    def read(self, path):
        data = self.raw(path)
        return {'path': path, 'encoding': 'base64', 'content': base64.b64encode(data).decode('ascii'),
                'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}

    def write(self, data):
        path = data.get('path'); parts(path)
        value = data.get('content')
        if not isinstance(value, str):
            raise ValueError('content must be a string')
        encoding = data.get('encoding', 'utf-8')
        if encoding == 'utf-8':
            content = value.encode('utf-8')
        elif encoding == 'base64':
            try: content = base64.b64decode(value, validate=True)
            except ValueError: raise ValueError('Invalid base64 content')
        else: raise ValueError('Use encoding=utf-8 or base64')
        if len(content) > MAX_FILE_BYTES: raise ValueError('File exceeds 512 KiB limit')
        expected = data.get('expected_sha256')
        creating = data.get('create') is True
        if not creating and (not isinstance(expected, str) or not re.fullmatch(r'[0-9a-f]{64}', expected)):
            raise ValueError('An existing file requires its expected_sha256 from read')
        with self.parent(path) as (parent, name):
            try: before = os.stat(name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError: before = None
            if creating:
                if before is not None: raise ValueError('Create refused: file already exists')
            else:
                if before is None: raise ValueError('File no longer exists')
                current = self.raw(path)
                if hashlib.sha256(current).hexdigest() != expected:
                    raise ValueError('Version conflict: read the file again')
            temporary = '.bridge-write-' + uuid.uuid4().hex
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(content); stream.flush(); os.fsync(stream.fileno())
                    if before is not None: os.fchown(stream.fileno(), before.st_uid, before.st_gid)
                    os.fchmod(stream.fileno(), stat.S_IMODE(before.st_mode) & 0o777 if before else 0o644)
                if creating:
                    # link creates the destination only if absent, never replacing an intervening file.
                    os.link(temporary, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
                    os.unlink(temporary, dir_fd=parent)
                else:
                    latest = os.stat(name, dir_fd=parent, follow_symlinks=False)
                    if (latest.st_ino, latest.st_mtime_ns, latest.st_ctime_ns, latest.st_size) != (before.st_ino, before.st_mtime_ns, before.st_ctime_ns, before.st_size):
                        raise ValueError('Version conflict during write')
                    os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
                os.fsync(parent)
            finally:
                try: os.unlink(temporary, dir_fd=parent)
                except FileNotFoundError: pass
        return {'path': path, 'sha256': hashlib.sha256(content).hexdigest(), 'size': len(content), 'created': creating}

    def rename(self, data):
        source = data.get('path')
        destination = data.get('destination')
        parts(source); parts(destination)
        if source == destination:
            raise ValueError('Source and destination must differ')
        expected = data.get('expected_sha256')
        if not isinstance(expected, str) or not re.fullmatch(r'[0-9a-f]{64}', expected):
            raise ValueError('Rename requires expected_sha256 from read')
        with self.parent(source) as (src_fd, src_name), self.parent(destination) as (dst_fd, dst_name):
            current = self.raw(source)
            if hashlib.sha256(current).hexdigest() != expected:
                raise ValueError('Version conflict: read the source again')
            before = os.stat(src_name, dir_fd=src_fd, follow_symlinks=False)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                raise ValueError('Source changed during rename')
            try:
                os.stat(dst_name, dir_fd=dst_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise ValueError('Destination already exists')
            # The link is created without replacing an existing destination.
            os.link(src_name, dst_name, src_dir_fd=src_fd, dst_dir_fd=dst_fd, follow_symlinks=False)
            try:
                linked = os.stat(dst_name, dir_fd=dst_fd, follow_symlinks=False)
                latest = os.stat(src_name, dir_fd=src_fd, follow_symlinks=False)
                if ((linked.st_dev, linked.st_ino) != (before.st_dev, before.st_ino)
                        or (latest.st_dev, latest.st_ino) != (before.st_dev, before.st_ino)
                        or latest.st_nlink != 2):
                    raise ValueError('Source changed during rename')
                # A cooperating writer must hold the same directory lock; without
                # that guarantee POSIX unlink cannot conditionally remove an inode.
                os.unlink(src_name, dir_fd=src_fd)
            except Exception:
                os.unlink(dst_name, dir_fd=dst_fd)
                raise
            os.fsync(src_fd); os.fsync(dst_fd)
        return {'path': source, 'destination': destination, 'renamed': True}

    def delete(self, data):
        path = data.get('path')
        parts(path)
        expected = data.get('expected_sha256')
        if not isinstance(expected, str) or not re.fullmatch(r'[0-9a-f]{64}', expected):
            raise ValueError('Delete requires expected_sha256 from read')
        with self.parent(path) as (fd, name):
            current = self.raw(path)
            if hashlib.sha256(current).hexdigest() != expected:
                raise ValueError('Version conflict: read the file again')
            os.unlink(name, dir_fd=fd)
            os.fsync(fd)
        return {'path': path, 'deleted': True}

    def mkdir(self, path):
        with self.parent(path) as (parent, name): os.mkdir(name, 0o755, dir_fd=parent)
        return {'path': path, 'created': True}

    def list(self, path='', recursive=False, offset=0, limit=200):
        if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError('Use offset>=0 and limit=1..500')
        parts(path, root_ok=True)
        entries=[]; visited=0; cutoff=False
        def walk(relative, depth):
            nonlocal visited,cutoff
            if depth > 20: cutoff=True; return
            with self.directory(relative) as directory:
                for name in sorted(os.listdir(directory)):
                    visited += 1
                    if visited > 10000: cutoff=True; return
                    child='/'.join(x for x in (relative,name) if x)
                    try: parts(child)
                    except ValueError: continue
                    info=os.stat(name,dir_fd=directory,follow_symlinks=False)
                    if stat.S_ISLNK(info.st_mode):
                        kind='symlink'
                    elif stat.S_ISDIR(info.st_mode):kind='directory'
                    elif stat.S_ISREG(info.st_mode) and info.st_nlink==1:kind='file'
                    else:continue
                    if len(entries) >= offset+limit+1: cutoff=True; return
                    entries.append({'path':child,'type':kind,'size':info.st_size if kind=='file' else None})
                    if recursive and kind=='directory':
                        walk(child,depth+1)
                        if cutoff:return
        walk('' if path=='.' else path,0)
        page=entries[offset:offset+limit]
        more=len(entries)>offset+limit or cutoff
        return {'path':path,'entries':page,'next_offset':offset+len(page) if more and page else None,
                'truncated':more,'scan_limit_reached':visited>10000}

    def search(self, path, query, offset=0):
        if not isinstance(query,str) or not query or len(query)>200:
            raise ValueError('Provide a literal query of 1..200 characters')
        listing=self.list(path,True,offset,100)
        matches=[]
        for entry in listing['entries']:
            if entry['type']!='file' or entry['size']>MAX_FILE_BYTES:continue
            try:text=self.raw(entry['path']).decode('utf-8')
            except UnicodeError:continue
            for number,line in enumerate(text.splitlines(),1):
                if query in line:
                    matches.append({'path':entry['path'],'line':number,'text':line[:500]})
                    if len(matches)>=200:
                        return {'matches':matches,'next_offset':offset,'truncated':True,
                                'resume_note':'Repeat with a narrower path/query; this page exceeded the match limit'}
        return {'matches':matches,'next_offset':listing['next_offset'],'truncated':listing['truncated']}
