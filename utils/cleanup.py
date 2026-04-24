import os
import time
import logging

def cleanup_old_files(app_config, max_age_seconds=600):
    """
    Deletes files in UPLOAD_FOLDER and RESULT_FOLDER that are older than max_age_seconds.
    """
    folders_to_clean = [app_config.get('UPLOAD_FOLDER'), app_config.get('RESULT_FOLDER')]
    now = time.time()
    
    for folder in folders_to_clean:
        if not folder or not os.path.exists(folder):
            continue
            
        for filename in os.listdir(folder):
            file_path = os.path.join(folder, filename)
            # Skip if it is not a file
            if not os.path.isfile(file_path):
                continue
                
            try:
                file_mtime = os.path.getmtime(file_path)
            except OSError:
                continue

            # If the file is older than max_age_seconds, delete it
            if now - file_mtime > max_age_seconds:
                try:
                    os.remove(file_path)
                    logging.info(f"Cleanup: Deleted old file: {file_path}")
                except Exception as e:
                    logging.error(f"Cleanup: Error deleting file {file_path}: {e}")

def init_scheduler(app):
    from apscheduler.schedulers.background import BackgroundScheduler
    scheduler = BackgroundScheduler(daemon=True)
    app_config = app.config
    
    def cleanup_job():
        cleanup_old_files(app_config, max_age_seconds=600)

    scheduler.add_job(cleanup_job, 'interval', minutes=5)
    scheduler.start()
