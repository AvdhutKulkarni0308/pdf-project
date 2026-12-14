"""Register all API blueprints with the Flask app."""


def register_blueprints(app) -> None:
    from .merge     import merge_bp
    from .split     import split_bp
    from .compress  import compress_bp
    from .convert   import convert_bp
    from .rotate    import rotate_bp
    from .protect   import protect_bp
    from .organize  import organize_bp
    from .watermark import watermark_bp
    from .download  import download_bp

    for bp in (
        merge_bp,
        split_bp,
        compress_bp,
        convert_bp,
        rotate_bp,
        protect_bp,
        organize_bp,
        watermark_bp,
        download_bp,
    ):
        app.register_blueprint(bp, url_prefix="/api")
