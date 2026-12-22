import React, { useEffect, useRef, useState } from 'react';
import jsQR from 'jsqr';

/**
 * Rear-camera QR reader. Calls onResult once with the decoded text.
 * Browsers only allow camera access on https:// or localhost.
 */
export const QrScanner = ({ onResult }) => {
  const videoRef = useRef(null);
  const onResultRef = useRef(onResult);
  onResultRef.current = onResult;
  const [error, setError] = useState('');

  useEffect(() => {
    let stream = null;
    let timer = null;
    let stopped = false;
    const canvas = document.createElement('canvas');

    const tick = () => {
      if (stopped) return;
      const video = videoRef.current;
      if (video && video.readyState >= 2 && video.videoWidth) {
        const scale = Math.min(1, 640 / video.videoWidth);
        canvas.width = Math.round(video.videoWidth * scale);
        canvas.height = Math.round(video.videoHeight * scale);
        const ctx = canvas.getContext('2d', { willReadFrequently: true });
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        const frame = ctx.getImageData(0, 0, canvas.width, canvas.height);
        const found = jsQR(frame.data, frame.width, frame.height);
        if (found?.data) {
          onResultRef.current(found.data);
          return;
        }
      }
      timer = setTimeout(tick, 200);
    };

    const start = async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        setError('Camera needs an https:// address. Type the code under the QR instead.');
        return;
      }
      try {
        const media = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: 'environment' },
        });
        if (stopped) {
          media.getTracks().forEach((t) => t.stop());
          return;
        }
        stream = media;
        videoRef.current.srcObject = media;
        await videoRef.current.play();
        tick();
      } catch {
        if (!stopped) setError('Could not open the camera. Allow access, or type the code under the QR.');
      }
    };

    start();

    return () => {
      stopped = true;
      clearTimeout(timer);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, []);

  if (error) {
    return <p className="text-xs font-mono text-amber-300">{error}</p>;
  }

  return <video ref={videoRef} muted playsInline className="w-full max-w-sm rounded-sm border border-[#00e575]/40" />;
};
