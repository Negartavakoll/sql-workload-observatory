package com.example.springboot.config;

import javax.sql.DataSource;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;

@Configuration(proxyBeanMethods = false)
@ConditionalOnProperty(prefix = "db-workload.rndb", name = "enabled", havingValue = "true")
public class RndbJdbcConfiguration {

  @Bean
  public DataSource rndbDataSource(RndbProperties properties) {
    properties.validate();
    DriverManagerDataSource dataSource = new DriverManagerDataSource();
    dataSource.setDriverClassName("com.microsoft.sqlserver.jdbc.SQLServerDriver");
    dataSource.setUrl(properties.jdbcUrl());
    if (properties.usesSqlAuthentication()) {
      dataSource.setUsername(properties.getUsername());
      dataSource.setPassword(properties.getPassword());
    }
    return dataSource;
  }

  @Bean
  public JdbcTemplate rndbJdbcTemplate(DataSource rndbDataSource, RndbProperties properties) {
    JdbcTemplate template = new JdbcTemplate(rndbDataSource);
    template.setQueryTimeout(properties.getQueryTimeoutSeconds());
    return template;
  }
}
