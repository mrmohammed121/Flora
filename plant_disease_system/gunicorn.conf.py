# Gunicorn configuration optimized for Render 512 MB RAM containers running PyTorch + OpenCV
workers = 1
worker_class = "gthread"
threads = 1
timeout = 120
graceful_timeout = 30
keepalive = 5
preload_app = False
