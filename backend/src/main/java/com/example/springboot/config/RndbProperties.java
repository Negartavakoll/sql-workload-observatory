package com.example.springboot.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "db-workload.rndb")
public class RndbProperties {

  private boolean enabled;
  private String host = "localhost";
  private String database = "RNDB";
  private String authMode = "sql";
  private String username = "";
  private String password = "";
  private boolean encrypt;
  private boolean trustServerCertificate = true;
  private int loginTimeoutSeconds = 10;
  private int queryTimeoutSeconds = 60;

  public boolean isEnabled() {
    return enabled;
  }

  public void setEnabled(boolean enabled) {
    this.enabled = enabled;
  }

  public String getHost() {
    return host;
  }

  public void setHost(String host) {
    this.host = host;
  }

  public String getDatabase() {
    return database;
  }

  public void setDatabase(String database) {
    this.database = database;
  }

  public String getAuthMode() {
    return authMode;
  }

  public void setAuthMode(String authMode) {
    this.authMode = authMode;
  }

  public String getUsername() {
    return username;
  }

  public void setUsername(String username) {
    this.username = username;
  }

  public String getPassword() {
    return password;
  }

  public void setPassword(String password) {
    this.password = password;
  }

  public boolean isEncrypt() {
    return encrypt;
  }

  public void setEncrypt(boolean encrypt) {
    this.encrypt = encrypt;
  }

  public boolean isTrustServerCertificate() {
    return trustServerCertificate;
  }

  public void setTrustServerCertificate(boolean trustServerCertificate) {
    this.trustServerCertificate = trustServerCertificate;
  }

  public int getLoginTimeoutSeconds() {
    return loginTimeoutSeconds;
  }

  public void setLoginTimeoutSeconds(int loginTimeoutSeconds) {
    this.loginTimeoutSeconds = loginTimeoutSeconds;
  }

  public int getQueryTimeoutSeconds() {
    return queryTimeoutSeconds;
  }

  public void setQueryTimeoutSeconds(int queryTimeoutSeconds) {
    this.queryTimeoutSeconds = queryTimeoutSeconds;
  }

  public boolean usesSqlAuthentication() {
    return "sql".equalsIgnoreCase(authMode);
  }

  public boolean usesWindowsAuthentication() {
    return "windows".equalsIgnoreCase(authMode);
  }

  public void validate() {
    if (!usesSqlAuthentication() && !usesWindowsAuthentication()) {
      throw new IllegalStateException("db-workload.rndb.auth-mode must be sql or windows");
    }
    if (loginTimeoutSeconds <= 0 || queryTimeoutSeconds <= 0) {
      throw new IllegalStateException("RNDB timeouts must be positive");
    }
    if (usesSqlAuthentication() && (isBlank(username) || password == null || password.isEmpty())) {
      throw new IllegalStateException(
          "db-workload.rndb.username and password are required for SQL authentication");
    }
  }

  public String jdbcUrl() {
    String serverValue = safe(host, "host");
    if (serverValue.regionMatches(true, 0, "tcp:", 0, 4)) {
      serverValue = serverValue.substring(4);
    }

    int port = 0;
    int comma = serverValue.lastIndexOf(',');
    if (comma >= 0) {
      String portText = serverValue.substring(comma + 1).trim();
      serverValue = serverValue.substring(0, comma).trim();
      try {
        port = Integer.parseInt(portText);
      } catch (NumberFormatException exception) {
        throw new IllegalStateException("db-workload.rndb.host contains an invalid port");
      }
    }
    if (port < 0 || port > 65535) {
      throw new IllegalStateException("db-workload.rndb.host port is out of range");
    }

    String instanceName = "";
    int slash = serverValue.indexOf('\\');
    if (slash >= 0) {
      instanceName = safe(serverValue.substring(slash + 1), "instance");
      serverValue = serverValue.substring(0, slash).trim();
    }
    if (serverValue.isEmpty()) {
      throw new IllegalStateException("db-workload.rndb.host must not be empty");
    }

    StringBuilder url = new StringBuilder("jdbc:sqlserver://").append(serverValue);
    if (port > 0) {
      url.append(':').append(port);
    }
    url.append(";databaseName=").append(safe(database, "database"));
    if (!instanceName.isEmpty()) {
      url.append(";instanceName=").append(instanceName);
    }
    url.append(";encrypt=").append(encrypt);
    url.append(";trustServerCertificate=").append(trustServerCertificate);
    url.append(";loginTimeout=").append(loginTimeoutSeconds);
    if (usesWindowsAuthentication()) {
      url.append(";integratedSecurity=true");
    }
    return url.toString();
  }

  private static String safe(String value, String field) {
    if (isBlank(value)) {
      throw new IllegalStateException("db-workload.rndb." + field + " must not be empty");
    }
    if (value.indexOf(';') >= 0 || value.indexOf('\n') >= 0 || value.indexOf('\r') >= 0) {
      throw new IllegalStateException("db-workload.rndb." + field + " contains invalid characters");
    }
    return value.trim();
  }

  private static boolean isBlank(String value) {
    return value == null || value.isBlank();
  }
}
