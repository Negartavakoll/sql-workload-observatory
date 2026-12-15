package com.example.springboot.config;

import static org.assertj.core.api.Assertions.assertThat;

import javax.sql.DataSource;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.jdbc.core.JdbcTemplate;

class RndbJdbcConfigurationTest {

  private final ApplicationContextRunner runner = new ApplicationContextRunner()
      .withUserConfiguration(RndbJdbcConfiguration.class)
      .withBean(RndbProperties.class, RndbJdbcConfigurationTest::sqlProperties);

  @Test
  void createsDataSourceAndJdbcTemplateWhenEnabled() {
    runner.withPropertyValues("db-workload.rndb.enabled=true").run(context -> {
      assertThat(context).hasSingleBean(DataSource.class);
      assertThat(context).hasSingleBean(JdbcTemplate.class);
      assertThat(context.getBean(DataSource.class))
          .hasFieldOrPropertyWithValue("url",
              "jdbc:sqlserver://localhost;databaseName=RNDB;encrypt=false"
                  + ";trustServerCertificate=true;loginTimeout=10");
    });
  }

  @Test
  void registersNothingWhenDisabled() {
    runner.withPropertyValues("db-workload.rndb.enabled=false").run(context -> {
      assertThat(context).doesNotHaveBean(DataSource.class);
      assertThat(context).doesNotHaveBean(JdbcTemplate.class);
    });
  }

  private static RndbProperties sqlProperties() {
    RndbProperties properties = new RndbProperties();
    properties.setHost("localhost");
    properties.setDatabase("RNDB");
    properties.setUsername("workload_user");
    properties.setPassword("test-password");
    return properties;
  }
}
