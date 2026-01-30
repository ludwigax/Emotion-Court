/**
 * Image upload utility functions.
 */

/**
 * Upload an image file to the server.
 * @param {File} file - File to upload
 * @returns {Promise<string>} Path to the uploaded image
 * @throws {Error} If upload fails
 */
export async function uploadImage(file) {
    const fd = new FormData();
    fd.append('file', file);
    const res = await fetch('/api/upload', { method: 'POST', body: fd });
    if (!res.ok) {
        let detail = 'Upload failed';
        try {
            const j = await res.json();
            if (j && j.detail) detail = j.detail;
        } catch {
            // Ignore JSON parse errors
        }
        throw new Error(detail);
    }
    const data = await res.json();
    return data.path;
}
