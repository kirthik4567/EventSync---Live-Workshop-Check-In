from app import create_app

app = create_app()

if __name__ == "__main__":
    # debug off by default; set FLASK_DEBUG=1 locally if you want auto-reload
    app.run(host="127.0.0.1", port=5000, threaded=True)
