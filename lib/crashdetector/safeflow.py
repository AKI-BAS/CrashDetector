# -*- coding: utf-8 -*-
"""Open safely, Revit side (pyRevit IronPython only).

Choosing and wording live in crashdetector.safeopen (pure, tested).
Hard rule: the user's model is never changed. A file is copied first and
only the copy gets its links switched off. A cloud model opens detached.
"""
import os
import time
import traceback

from crashdetector import safeopen
from crashdetector.log import log

CHUNK = 8 * 1024 * 1024


def documents():
    from System import Environment
    return Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments)


def open_paths(app):
    """Paths and cloud model guids of the models open now (lower case)."""
    out = set()
    for doc in app.Documents:
        try:
            if doc.IsFamilyDocument or doc.IsLinked:
                continue
            if getattr(doc, "IsModelInCloud", False):
                out.add(str(doc.GetCloudModelPath().GetModelGUID()).lower())
                continue
            out.add((doc.PathName or "").lower())
            if doc.IsWorkshared:
                from Autodesk.Revit.DB import ModelPathUtils
                central = doc.GetWorksharingCentralModelPath()
                if central is not None:
                    out.add((ModelPathUtils.ConvertModelPathToUserVisiblePath(central) or "").lower())
        except Exception:   # noqa: BLE001 - odd document, skip it
            pass
    return out


def _free_bytes(folder):
    from System.IO import DriveInfo, Path
    return DriveInfo(Path.GetPathRoot(folder)).AvailableFreeSpace


def copy_with_progress(src, dest):
    """Copy src to a NEW file dest, in chunks, with a progress bar.
    The source is opened read-only and shared, so Revit or others can keep using it."""
    from System.IO import File, FileMode, FileAccess, FileShare, FileStream
    from System import Array, Byte
    from pyrevit import forms
    size = os.path.getsize(src)
    folder = os.path.dirname(dest)
    if not os.path.isdir(folder):
        os.makedirs(folder)
    if os.path.exists(dest):
        raise IOError("%s already exists" % dest)
    if _free_bytes(folder) < size * 1.2:
        raise IOError("Not enough free disk space for a copy (%d MB needed)." % (size // (1024 * 1024) + 1))
    part = dest + ".partial"
    buf = Array.CreateInstance(Byte, CHUNK)
    mb = max(1, size // (1024 * 1024))
    with forms.ProgressBar(title="Copying %s ({value} of {max_value} MB)" % os.path.basename(src)) as pb:
        fin = FileStream(src, FileMode.Open, FileAccess.Read, FileShare.ReadWrite)
        try:
            fout = FileStream(part, FileMode.CreateNew, FileAccess.Write)
            try:
                done = 0
                while True:
                    n = fin.Read(buf, 0, CHUNK)
                    if n <= 0:
                        break
                    fout.Write(buf, 0, n)
                    done += n
                    pb.update_progress(min(done // (1024 * 1024), mb), mb)
            finally:
                fout.Close()
        finally:
            fin.Close()
    File.Move(part, dest)
    return dest


def unload_links(copy):
    """Switch the Revit links off in the COPY (never the original).
    Returns how many links were switched off."""
    from Autodesk.Revit.DB import ExternalFileReferenceType, ModelPathUtils, TransmissionData
    mp = ModelPathUtils.ConvertUserVisiblePathToModelPath(copy)
    td = TransmissionData.ReadTransmissionData(mp)
    if td is None:
        return 0
    n = 0
    for rid in td.GetAllExternalFileReferenceIds():
        ref = td.GetLastSavedReferenceData(rid)
        if ref.ExternalFileReferenceType == ExternalFileReferenceType.RevitLink:
            td.SetDesiredReferenceData(rid, ref.GetPath(), ref.PathType, False)
            n += 1
    if n:
        TransmissionData.WriteTransmissionData(mp, td)
    return n


def _options(opts, workshared):
    from Autodesk.Revit.DB import (DetachFromCentralOption, OpenOptions, WorksetConfiguration,
                                   WorksetConfigurationOption)
    o = OpenOptions()
    if workshared:
        o.DetachFromCentralOption = DetachFromCentralOption.DetachAndPreserveWorksets
        if opts.get("close_worksets"):
            o.SetOpenWorksetsConfiguration(WorksetConfiguration(WorksetConfigurationOption.CloseAllWorksets))
    o.Audit = bool(opts.get("audit"))
    return o


def _is_workshared(path):
    from Autodesk.Revit.DB import BasicFileInfo
    try:
        return bool(BasicFileInfo.Extract(path).IsWorkshared)
    except Exception:   # noqa: BLE001 - can't tell: detaching a non-shared file is refused, so ask Revit
        return False


def _cloud_paths(c):
    """Cloud model paths to try, the journal's region first."""
    from System import Guid
    from Autodesk.Revit.DB import ModelPathUtils
    regions = []
    want = (c.get("region") or "").upper()
    names = [a for a in dir(ModelPathUtils) if a.startswith("CloudRegion")]
    values = [getattr(ModelPathUtils, a) for a in names]
    for v in values:
        if str(v).upper() == want:
            regions.append(v)
    for pref in ("US", "EMEA"):
        for v in values:
            if str(v).upper() == pref and v not in regions:
                regions.append(v)
    for v in values:
        if v not in regions:
            regions.append(v)
    pg, mg = Guid(c["project_guid"]), Guid(c["model_guid"])
    return [ModelPathUtils.ConvertCloudGUIDsToCloudPath(r, pg, mg) for r in regions]


def cleanup(folder):
    """Remove old safe copies (only *_SAFE_<stamp>.rvt in our own folder)."""
    try:
        files = [(os.path.join(folder, f), os.path.getmtime(os.path.join(folder, f)))
                 for f in os.listdir(folder)]
    except OSError:
        return
    for p in safeopen.cleanup_plan(files):
        try:
            os.remove(p)
        except OSError:
            log("Open safely: could not remove old copy %s" % p)


def open_safely(uiapp, c, opts):
    """Do it. Returns a short note for the user."""
    if c["kind"] == "cloud":
        last = None
        for mp in _cloud_paths(c):
            try:
                uiapp.OpenAndActivateDocument(mp, _options(opts, True), False)
                log("Open safely: opened cloud model %s detached" % c["name"])
                return "Opened %s detached from the cloud. Worksets start closed." % c["name"]
            except Exception as err:   # noqa: BLE001 - wrong region: try the next one
                last = err
        raise last or IOError("Could not open the cloud model.")
    folder = safeopen.copy_folder(documents())
    cleanup(folder)
    dest = safeopen.copy_path(folder, c["name"], time.strftime("%Y-%m-%dT%H:%M:%S"))
    copy_with_progress(c["path"], dest)
    links = 0
    if opts.get("unload_links"):
        try:
            links = unload_links(dest)
        except Exception:   # noqa: BLE001 - still open it, just say so
            log("Open safely: could not switch links off in %s:\n%s" % (dest, traceback.format_exc()))
            links = -1
    shared = _is_workshared(dest)
    from Autodesk.Revit.DB import ModelPathUtils
    uiapp.OpenAndActivateDocument(ModelPathUtils.ConvertUserVisiblePathToModelPath(dest),
                                  _options(opts, shared), False)
    log("Open safely: %s copied to %s and opened (links off: %s)" % (c["path"], dest, links))
    note = "Opened a safe copy: %s" % dest
    if links > 0:
        note += "\n%d Revit link%s switched off in the copy." % (links, "" if links == 1 else "s")
    elif links < 0:
        note += "\nThe links could not be switched off, so they load as usual."
    return note


def run(uiapp, rows, preselect=None):
    """Show the Open Safely window, then open what was picked.
    rows: from report.build_rows. preselect: a session to pick its model."""
    from pyrevit import forms
    cands = safeopen.candidates(rows, open_paths(uiapp.Application))
    first = None
    if preselect is not None:
        first = safeopen.model_for_session(preselect, cands)
    try:
        from crashdetector import ui
        win = ui.OpenSafelyWindow(cands, first)
        win.show_dialog()
        picked = win.result
    except Exception:   # noqa: BLE001 - never leave the user with nothing
        log("Open Safely window failed, using plain lists:\n" + traceback.format_exc())
        picked = plain(cands)
    if not picked:
        return
    c, opts = picked
    try:
        note = open_safely(uiapp, c, opts)
    except Exception as err:   # noqa: BLE001
        log("Open safely failed for %s:\n%s" % (c.get("name"), traceback.format_exc()))
        forms.alert("Could not open %s safely: %s\n\nYour model was not changed." % (c["name"], err))
        return
    try:
        forms.toast(note, title="CrashDetector", appid="CrashDetector")
    except Exception:   # noqa: BLE001 - the note is a bonus
        pass


def plain(cands):
    from pyrevit import forms
    usable = [c for c in cands if not safeopen.blocker(c)]
    labels = ["%s  |  %s  |  %s" % (c["name"], safeopen.card(c)["sub"], safeopen.why(c)) for c in usable]
    labels.append("Browse for a file...")
    picked = forms.SelectFromList.show(labels, title="Open safely: pick a model", button_name="Open safely",
                                       multiselect=False, width=900)
    if not picked:
        return None
    if picked == labels[-1]:
        path = forms.pick_file(file_ext="rvt")
        if not path:
            return None
        c = safeopen.browse_candidate(path)
    else:
        c = usable[labels.index(picked)]
    return c, safeopen.default_options(c)
