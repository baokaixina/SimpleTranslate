// Run as a Java source file with the Fabric 1.12.2 release jar and Gson on the classpath.
import com.yourname.simpletranslate.legacy.LegacyFabricRuntime;
import java.io.*;
import java.net.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;

class LegacyWorkerTest {
    static final CountDownLatch started = new CountDownLatch(1), release = new CountDownLatch(1);
    static final AtomicInteger requests = new AtomicInteger();
    static final Thread caller = Thread.currentThread();

    public static void main(String[] args) throws Exception {
        URL.setURLStreamHandlerFactory(protocol -> "fixture".equals(protocol) ? new URLStreamHandler() {
            protected URLConnection openConnection(URL url) {
                requests.incrementAndGet();
                return new HttpURLConnection(url) {
                    public void connect() {}
                    public void disconnect() {}
                    public boolean usingProxy() { return false; }
                    public OutputStream getOutputStream() { return OutputStream.nullOutputStream(); }
                    public int getResponseCode() {
                        if (Thread.currentThread() == caller) throw new AssertionError("renderer performed IO");
                        started.countDown();
                        try {
                            if (!release.await(3, TimeUnit.SECONDS)) throw new AssertionError("renderer blocked");
                        } catch (InterruptedException e) { throw new AssertionError(e); }
                        return requests.get() == 1 ? 503 : 200;
                    }
                    public InputStream getInputStream() {
                        return new ByteArrayInputStream("{\"choices\":[{\"message\":{\"content\":\"Done\"}}]}".getBytes());
                    }
                };
            }
        } : null);
        for (String key : new String[]{"endpoint", "apiKey"}) {
            var field = LegacyFabricRuntime.class.getDeclaredField(key);
            field.setAccessible(true);
            field.set(null, key.equals("endpoint") ? "fixture://memory" : "test");
        }
        String first = "First";
        if (!first.equals(LegacyFabricRuntime.translate(first)) || !started.await(3, TimeUnit.SECONDS))
            throw new AssertionError("no asynchronous request");
        for (int i = 0; i < 100; i++) LegacyFabricRuntime.translate(first);
        release.countDown();
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(3);
        while (!"Done".equals(LegacyFabricRuntime.translate("Second"))) {
            if (System.nanoTime() > deadline) throw new AssertionError("no cached result");
            Thread.sleep(10);
        }
        // Drain the FIFO with a third key to observe any duplicate retries.
        LegacyFabricRuntime.translate(first);
        while (!"Done".equals(LegacyFabricRuntime.translate("Third"))) {
            if (System.nanoTime() > deadline) throw new AssertionError("worker stalled");
            Thread.sleep(10);
        }
        if (requests.get() != 3) throw new AssertionError("duplicate or unthrottled request");
        System.out.println("PASS: nonblocking, in-flight deduplication, failure cooldown and cache");
    }
}
