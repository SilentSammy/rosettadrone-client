/**
 * This class receives the data decoded using NativeHelper + ffmpeg.
 * The data is then streamed using RTP to an external gStreamer node.
 * The destination IP and port number are stored in the settings.
 *
 * See: https://github.com/The1only/rosettadrone/issues/131
 *
 * Based on: https://github.com/DJI-Mobile-SDK-Tutorials/Android-VideoStreamDecodingSample
 * This implements the demoType == USE_SURFACE_VIEW_DEMO_DECODER
 *
 * JNI -> onDataRecv() -> splitNALs() -> sendNAL() -> H264Packetizer
 **/

package sq.rogue.rosettadrone.video;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.os.Binder;
import android.os.Build;
import android.os.IBinder;
import android.util.Log;

import java.io.ByteArrayInputStream;
import java.net.InetAddress;
import java.net.UnknownHostException;

import androidx.annotation.Nullable;
import androidx.annotation.RequiresApi;

public class VideoService extends Service implements NativeHelper.NativeDataListener {

    private static final String TAG = VideoService.class.getSimpleName();
    protected H264Packetizer mPacketizer;
    protected Thread thread;
    private boolean isRunning = false;

    // Binder given to clients
    private final IBinder binder = new LocalBinder();

    private String mip;
    private int mvideoPort;
    private int mvideoBitrate = 3000;
    private int mencodeSpeed = 2;

    @Override
    public void onCreate() {
        Log.e(TAG, "oncreate Video ");

        if (mPacketizer != null && mPacketizer.getRtpSocket() != null)
            mPacketizer.getRtpSocket().close();

        mPacketizer = new H264Packetizer();
        initVideoStreamDecoder();
        super.onCreate();
    }

    @Override
    public void onDestroy() {
        setActionDroneDisconnected();
    }

    public class LocalBinder extends Binder {
        public VideoService getInstance() {
            return VideoService.this;
        }
    }

    @Nullable
    @Override
    public IBinder onBind(Intent intent) {
        return binder;
    }

    @RequiresApi(api = Build.VERSION_CODES.O)
    private String createNotificationChannel() {
        String channelID = "video_service";
        String channelName = "RosettaDrone 3 Video Service";
        NotificationChannel chan = new NotificationChannel(channelID, channelName, NotificationManager.IMPORTANCE_DEFAULT);
        chan.setLightColor(Color.BLUE);
        chan.setLockscreenVisibility(Notification.VISIBILITY_PRIVATE);
        NotificationManager service = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        service.createNotificationChannel(chan);
        return channelID;
    }

    public void setParameters(String ip, int videoPort, int videoBitrate, int encodeSpeed) {
        Log.e(TAG, "setParameters");
        mip = ip;
        mvideoPort = videoPort;
        mvideoBitrate = videoBitrate;
        mencodeSpeed = encodeSpeed;
        initPacketizer(mip, mvideoPort, mvideoBitrate, mencodeSpeed);
    }

    public void setDualVideo(boolean dualVideo) {
        mPacketizer.socket.UseDualVideo(dualVideo);
    }

    private void setActionDroneDisconnected() {
        stopForeground(true);
        isRunning = false;

        if (thread != null) {
            thread.interrupt();
            thread = null;
        }
    }

    private void initVideoStreamDecoder() {
        NativeHelper.getInstance().init();
        NativeHelper.getInstance().setDataListener(this);
    }

    private void initPacketizer(String ip, int videoPort, int videoBitrate, int encodeSpeed) {
        Log.i(TAG, "Gst initPacketizer. ");

        try {
            mPacketizer.getRtpSocket().setDestination(InetAddress.getByName(ip), videoPort, videoPort);
        } catch (UnknownHostException e) {
            Log.e(TAG, "Error setting destination for RTP packetizer", e);
        }

        isRunning = true;
    }

    public boolean isRunning() {
        return isRunning;
    }

    public void splitNALs(byte[] buffer) {
        // DJI feeds may use either three-byte or four-byte Annex-B start codes.
        // H264Packetizer expects a four-byte prefix, so split every NAL and
        // normalize its prefix before packetization. The previous implementation
        // recognized only 00 00 00 01 and could merge/drop an IDR NAL that used
        // 00 00 01, leaving receivers with SPS/PPS and P-frames but no keyframe.
        int nalStart = -1;
        int startCodeLength = 0;

        for (int i = 0; i < buffer.length - 2; i++) {
            int foundLength = annexBStartCodeLength(buffer, i);
            if (foundLength == 0)
                continue;

            if (nalStart >= 0)
                sendNormalizedNAL(buffer, nalStart + startCodeLength, i);

            nalStart = i;
            startCodeLength = foundLength;
            i += foundLength - 1;
        }

        if (nalStart >= 0) {
            sendNormalizedNAL(buffer, nalStart + startCodeLength, buffer.length);
        } else if (buffer.length > 0) {
            // Preserve support for an already unprefixed single NAL.
            sendNormalizedNAL(buffer, 0, buffer.length);
        }
    }

    private int annexBStartCodeLength(byte[] buffer, int offset) {
        if (offset + 3 < buffer.length
                && buffer[offset] == 0
                && buffer[offset + 1] == 0
                && buffer[offset + 2] == 0
                && buffer[offset + 3] == 1) {
            return 4;
        }
        if (offset + 2 < buffer.length
                && buffer[offset] == 0
                && buffer[offset + 1] == 0
                && buffer[offset + 2] == 1) {
            return 3;
        }
        return 0;
    }

    private void sendNormalizedNAL(byte[] buffer, int payloadStart, int payloadEnd) {
        if (payloadStart >= payloadEnd)
            return;

        byte[] packet = new byte[4 + payloadEnd - payloadStart];
        packet[3] = 1;
        System.arraycopy(buffer, payloadStart, packet, 4, payloadEnd - payloadStart);
        sendNAL(packet);
    }

    protected void sendNAL(byte[] buffer) {
        // Pack a single NAL for RTP and send
        if (mPacketizer != null) {
            mPacketizer.setInputStream(new ByteArrayInputStream(buffer));
            mPacketizer.run();
        }
    }

    @Override
    public void onDataRecv(byte[] data, int size, int frameNum, boolean isKeyFrame, int width, int height) {
        if (size > 0 && isRunning) {
            // Pack the raw H.264 stream...
            try {
                splitNALs(data);
            } catch (Exception e){
                Log.d("VideoService",Log.getStackTraceString(e));
            }
        }
    }
}
