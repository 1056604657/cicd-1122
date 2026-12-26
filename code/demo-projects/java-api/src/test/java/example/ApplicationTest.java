package example;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.test.web.servlet.MockMvc;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(useMainMethod = SpringBootTest.UseMainMethod.ALWAYS, properties = {"APP_ENV=stg", "APP_REVISION=test"})
@AutoConfigureMockMvc
class ApplicationTest {
    @Autowired MockMvc api;

    @Test void contract() throws Exception {
        for (String endpoint : new String[]{"/healthz", "/readyz"}) {
            api.perform(get(endpoint)).andExpect(status().isOk()).andExpect(content().string("ok"));
        }
        api.perform(get("/")).andExpect(jsonPath("$.environment").value("stg"));
        api.perform(get("/version")).andExpect(content().string("test"));
        api.perform(get("/missing")).andExpect(status().isNotFound());
    }
}
