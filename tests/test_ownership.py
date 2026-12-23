import pytest

from dotrys.ownership import DataDirectoryLock


def test_only_one_process_can_own_data_directory(tmp_path):
    with DataDirectoryLock(tmp_path):
        with pytest.raises(RuntimeError, match="already"):
            with DataDirectoryLock(tmp_path):
                pytest.fail("A second service acquired the queue")
    with DataDirectoryLock(tmp_path):
        pass  # Closing releases the lock; the persistent lock file is harmless.
