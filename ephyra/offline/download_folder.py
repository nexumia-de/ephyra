"""Changing the download folder at work: what happens to downloads that
are not finished, the offer to move the finished ones, a folder that
comes back (docs/downloads.md#a-folder-of-your-own). No GTK."""
import logging

from phosh_toolkit.downloads import FOLDER

from ephyra.offline import plan, relocate

log = logging.getLogger("ephyra.offline")


def change(downloads, folder):
    """Use `folder` ("" for the app's directory) for new downloads. What
    is queued starts again there; finished downloads stay where they
    are until `move()`. Returns how many finished downloads are in
    another place now."""
    folder = folder or ""
    if folder == downloads.folder:
        return len(relocate.elsewhere(downloads.index, folder))
    cancel_move(downloads)
    engine = downloads.downloader
    for job in engine.media.jobs():
        if plan.is_converted(job.id):
            downloads._stop_encoding(job.id)
        engine.media.cancel(job.id)
    downloads.folder = folder
    account = downloads.conn.account
    account.download_folder = folder
    downloads.conn.save()
    engine.use_folder(folder)
    for record in downloads.index.incomplete():
        relocate.rehome(downloads.index, record, folder)
    downloads._queue_missing()
    downloads.emit("changed")
    return len(relocate.elsewhere(downloads.index, folder))


def cancel_move(downloads):
    if downloads._mover is not None:
        downloads._mover.cancel()
        downloads._mover = None


def move(downloads, finished):
    """Copy the finished downloads that are elsewhere into the download
    folder, one after another; each old file goes after its copy is
    complete. `finished(moved, error)` when done (error "" if all went
    well)."""
    index, folder = downloads.index, downloads.folder
    moves = relocate.plan_moves(index, folder)
    root = index.root if not folder else folder
    done = []

    def one(move):
        record = move.record
        if downloads.index.get(record.id) is not record:
            # Removed while it was copied: the copies are Ephyra's own.
            relocate.discard(root, [rel for _src, rel in move.pairs])
            return
        index.delete_files([rel for rel, kind in record.files.items()
                            if kind != plan.IMAGE], record)
        images = {rel: kind for rel, kind in record.files.items() if kind == plan.IMAGE}
        record.files = {**images, move.targets.media: plan.MEDIA,
                        **{rel: plan.SUBTITLE for rel in move.targets.subtitles.values()}}
        record.streams = {rel: number for number, rel in move.targets.subtitles.items()}
        record.done = [rel for rel in record.done if rel in images] + [
            rel for rel in record.files if rel not in images]
        record.home = folder
        index.save()
        done.append(record.id)
        downloads.emit("changed")

    def end(error):
        downloads._mover = None
        if error == "cancelled":
            return
        finished(len(done), error)

    mover = relocate.Mover(root, bool(folder), moves, one, end)
    cancel_move(downloads)
    downloads._mover = mover
    if not moves:
        end("")
        return
    mover.start()


def may_be_back(downloads):
    """A drive was mounted: when the folder is there again, the queue
    that waited for it goes on."""
    blocked = downloads.downloader.blocked
    if getattr(blocked, "kind", None) == FOLDER and downloads.folder_problem() is None:
        downloads.downloader.resume()
    downloads.emit("changed")
