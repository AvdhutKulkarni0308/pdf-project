from flask import Flask, render_template, request, send_from_directory, jsonify
import os
from werkzeug.utils import secure_filename
from utils.merge import merge_pdfs, allowed_file, MAX_FILE_SIZE, MAX_TOTAL_SIZE
from utils.split import split_pdf
from utils.convert import convert_image_to_pdf
from utils.compress import compress_pdf
from utils.rotate import rotate_pdf
from config import config
from utils.cleanup import init_scheduler
import uuid

def create_app(config_name='production'):
    app = Flask(__name__)
    app.config.from_object(config[config_name])

    # Ensure the upload and result folders exist
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(app.config['RESULT_FOLDER'], exist_ok=True)

    # Start background cleanup scheduler to delete old files
    init_scheduler(app)

    @app.route('/')
    def index():
        return render_template('index.html')

    @app.route('/merge', methods=['POST'])
    def merge():
        files = request.files.getlist('files')
        if not files or files[0].filename == '':
            return jsonify({'error': 'No files selected'}), 400

        # Validate total size
        total_size = 0
        for file in files:
            file.seek(0, os.SEEK_END)
            total_size += file.tell()
            file.seek(0)  # Reset file pointers after reading
        
        if total_size > MAX_TOTAL_SIZE:
            return jsonify({'error': 'Total file size too large (max 50MB)'}), 400

        file_paths = []
        try:
            for file in files:
                if not allowed_file(file.filename):
                    return jsonify({'error': 'Invalid file type. Only PDFs are allowed.'}), 400
                
                file.seek(0, os.SEEK_END)
                file_size = file.tell()
                file.seek(0)

                if file_size > MAX_FILE_SIZE:
                    return jsonify({'error': 'One of the files exceeds the maximum allowed size (max 10MB per file)'}), 400
                    
                filename = secure_filename(file.filename)
                file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(file_path)
                file_paths.append(file_path)

            output_filename = f'merged_{uuid.uuid4().hex}.pdf'
            output_path = os.path.join(app.config['RESULT_FOLDER'], output_filename)

            merge_pdfs(file_paths, output_path)

            file_size = os.path.getsize(output_path)
            return jsonify({
                'success': True,
                'filename': output_filename,
                'size': file_size,
                'download_url': f'/download/{output_filename}'
            })

        except Exception as e:
            return jsonify({'error': f'An error occurred: {str(e)}'}), 500
        finally:
            for path in file_paths:
                try:
                    if os.path.exists(path):
                        os.remove(path)
                except Exception as e:
                    app.logger.error(f"Error cleaning up file {path}: {str(e)}")

    @app.route('/split', methods=['POST'])
    def split():
        if 'file' not in request.files:
            return jsonify({'error': 'No file selected'}), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400

        if not allowed_file(file.filename):
            return jsonify({'error': 'Invalid file type. Only PDFs are allowed.'}), 400

        try:
            filename = secure_filename(file.filename)
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(file_path)

            page_number = int(request.form.get('page', 1))
            output_files = split_pdf(file_path, page_number, app.config['RESULT_FOLDER'])

            os.remove(file_path)

            files_info = []
            for fname in output_files:
                fpath = os.path.join(app.config['RESULT_FOLDER'], fname)
                files_info.append({
                    'filename': fname,
                    'size': os.path.getsize(fpath) if os.path.exists(fpath) else 0,
                    'download_url': f'/download/{fname}'
                })

            return jsonify({'success': True, 'files': files_info})

        except ValueError as e:
            return jsonify({'error': str(e)}), 400
        except Exception as e:
            return jsonify({'error': f'An error occurred: {str(e)}'}), 500

    @app.route('/convert', methods=['POST'])
    def convert():
        if 'image' not in request.files:
            return jsonify({'error': 'No image selected'}), 400

        file = request.files['image']
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400

        try:
            filename = secure_filename(file.filename)
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(file_path)

            output_filename = f"{os.path.splitext(filename)[0]}_{uuid.uuid4().hex}.pdf"
            output_path = os.path.join(app.config['RESULT_FOLDER'], output_filename)

            with open(output_path, 'wb') as output_file:
                pdf_bytes = convert_image_to_pdf(file_path)
                output_file.write(pdf_bytes)

            os.remove(file_path)

            file_size = os.path.getsize(output_path)
            return jsonify({
                'success': True,
                'filename': output_filename,
                'size': file_size,
                'download_url': f'/download/{output_filename}'
            })

        except Exception as e:
            return jsonify({'error': f'An error occurred: {str(e)}'}), 500

    @app.route('/compress', methods=['POST'])
    def compress():
        if 'file' not in request.files:
            return jsonify({'error': 'No file selected'}), 400

        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400

        if not allowed_file(file.filename):
            return jsonify({'error': 'Invalid file type. Only PDFs are allowed.'}), 400

        try:
            filename = secure_filename(file.filename)
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(file_path)

            original_size = os.path.getsize(file_path)
            output_filename = f'compressed_{uuid.uuid4().hex}_{filename}'
            output_path = os.path.join(app.config['RESULT_FOLDER'], output_filename)

            writer = compress_pdf(file_path)
            with open(output_path, 'wb') as output_file:
                writer.write(output_file)

            os.remove(file_path)

            compressed_size = os.path.getsize(output_path)
            reduction = round((1 - compressed_size / original_size) * 100, 1) if original_size > 0 else 0

            return jsonify({
                'success': True,
                'filename': output_filename,
                'size': compressed_size,
                'original_size': original_size,
                'reduction': reduction,
                'download_url': f'/download/{output_filename}'
            })

        except Exception as e:
            return jsonify({'error': f'An error occurred: {str(e)}'}), 500

    @app.route('/rotate', methods=['POST'])
    def rotate():
        if 'file' not in request.files:
            return jsonify({'error': 'No file selected'}), 400

        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400

        if not allowed_file(file.filename):
            return jsonify({'error': 'Invalid file type. Only PDFs are allowed.'}), 400

        try:
            filename = secure_filename(file.filename)
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(file_path)

            degrees = int(request.form.get('degrees', 90))
            if degrees not in [90, 180, 270]:
                return jsonify({'error': 'Rotation must be 90, 180, or 270 degrees'}), 400

            output_filename = f'rotated_{uuid.uuid4().hex}_{filename}'
            output_path = os.path.join(app.config['RESULT_FOLDER'], output_filename)

            rotate_pdf(file_path, output_path, degrees)
            os.remove(file_path)

            file_size = os.path.getsize(output_path)
            return jsonify({
                'success': True,
                'filename': output_filename,
                'size': file_size,
                'download_url': f'/download/{output_filename}'
            })

        except Exception as e:
            return jsonify({'error': f'An error occurred: {str(e)}'}), 500

    @app.route('/download/<filename>')
    def download_file(filename):
        return send_from_directory(app.config['RESULT_FOLDER'], filename, as_attachment=True)

    return app

# Create the application instance
app = create_app(os.getenv('FLASK_ENV', 'production'))

if __name__ == '__main__':
    app.run(debug=True)