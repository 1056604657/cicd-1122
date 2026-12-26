package main

import (
	"github.com/gin-gonic/gin"
	"log"
	"net/http"
	"os"
)

var revision = "local"

func router() *gin.Engine {
	r := gin.New()
	r.Use(gin.Recovery())
	live := func(c *gin.Context) { c.String(http.StatusOK, "ok") }
	r.GET("/healthz", live)
	r.GET("/readyz", live)
	r.GET("/version", func(c *gin.Context) { c.String(http.StatusOK, revision) })
	r.GET("/", func(c *gin.Context) {
		c.JSON(http.StatusOK, gin.H{"service": "go-api", "environment": os.Getenv("APP_ENV")})
	})
	return r
}

func main() {
	if err := router().Run(":8080"); err != nil {
		log.Fatal(err)
	}
}
