package com.example.springboot.config;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.SynchronousQueue;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration
public class LiveMetricsConfig {

  @Bean(name = "liveMetricsExecutor", destroyMethod = "shutdown")
  public ExecutorService liveMetricsExecutor(ExperimentStorageProperties properties) {
    int threads = Math.max(1, properties.getLiveMaxConnections());
    ThreadFactory factory = new ThreadFactory() {
      private final AtomicInteger counter = new AtomicInteger();

      @Override
      public Thread newThread(Runnable runnable) {
        Thread thread = new Thread(runnable, "live-sse-" + counter.incrementAndGet());
        thread.setDaemon(true);
        return thread;
      }
    };
    return new ThreadPoolExecutor(
        threads,
        threads,
        0L,
        TimeUnit.MILLISECONDS,
        new SynchronousQueue<>(),
        factory,
        new ThreadPoolExecutor.AbortPolicy());
  }
}
