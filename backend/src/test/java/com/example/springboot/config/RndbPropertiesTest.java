package com.example.springboot.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;

class RndbPropertiesTest {

  @Test
  void buildsSqlServerUrlWithInstanceAndPort() {
    RndbProperties properties = new RndbProperties();
    properties.setHost("dbhost\\RNDB,1433");
    properties.setDatabase("RNDB");
    properties.setUsername("workload_user");
    properties.setPassword("test-password");
    properties.setEncrypt(true);
    properties.setTrustServerCertificate(false);

    assertThat(properties.jdbcUrl())
        .isEqualTo("jdbc:sqlserver://dbhost:1433;databaseName=RNDB;instanceName=RNDB"
            + ";encrypt=true;trustServerCertificate=false;loginTimeout=10");
  }

  @Test
  void windowsAuthenticationDoesNotRequireSqlCredentials() {
    RndbProperties properties = new RndbProperties();
    properties.setHost("localhost");
    properties.setAuthMode("windows");
    properties.validate();

    assertThat(properties.jdbcUrl()).contains("integratedSecurity=true");
  }

  @Test
  void sqlAuthenticationRequiresCredentials() {
    RndbProperties properties = new RndbProperties();
    properties.setHost("localhost");

    assertThatThrownBy(properties::validate).isInstanceOf(IllegalStateException.class);
  }

  @Test
  void rejectsUnknownAuthenticationMode() {
    RndbProperties properties = new RndbProperties();
    properties.setAuthMode("kerberos");

    assertThatThrownBy(properties::validate).isInstanceOf(IllegalStateException.class);
  }
}
