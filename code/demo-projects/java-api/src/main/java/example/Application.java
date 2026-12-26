package example;

import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@SpringBootApplication
@RestController
public class Application {
    @Value("${APP_ENV:local}")
    String environment;

    @Value("${APP_REVISION:local}")
    String revision;

    @GetMapping({"/healthz", "/readyz"})
    String ready() { return "ok"; }

    @GetMapping("/version")
    String version() { return revision; }

    @GetMapping("/")
    Map<String, String> home() {
        return Map.of("service", "java-api", "environment", environment);
    }

    public static void main(String[] args) {
        SpringApplication.run(Application.class, args);
    }
}
